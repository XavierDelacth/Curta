import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import get_current_user, hash_password, require_admin, verify_password
from app.db.database import get_db
from app.models import Comentario, CurtaMetragem, Favorito, Role, SolicitacaoPermissao, SystemLog, User
from app.schemas.schemas import PasswordChange, SolicitacaoPermissaoOut, UserOut, UserStats, UserUpdate

router = APIRouter()


async def _get_user_or_404(user_id: str, db: AsyncSession) -> User:
    """Busca utilizador por ID. Lança 404 se não existir."""
    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilizador não encontrado")
    return user


# ─── GET /me ─────────────────────────────────────────────────────────────────

@router.get("/me", response_model=UserOut)
async def obter_meu_perfil(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna o perfil do utilizador autenticado."""
    user = await _get_user_or_404(current_user["sub"], db)
    return user


@router.get("/me/stats", response_model=UserStats)
async def obter_minhas_estatisticas(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna as estatísticas do utilizador autenticado (uploads, favoritos, comentários)."""
    user_id = uuid.UUID(current_user["sub"])

    uploads_result = await db.execute(
        select(func.count()).select_from(CurtaMetragem).where(CurtaMetragem.autor_id == user_id)
    )
    favoritos_result = await db.execute(
        select(func.count()).select_from(Favorito).where(
            Favorito.utilizador_id == user_id,
            Favorito.eliminado_em.is_(None),
        )
    )
    comentarios_result = await db.execute(
        select(func.count()).select_from(Comentario).where(
            Comentario.utilizador_id == user_id,
            Comentario.eliminado_em.is_(None),
        )
    )

    return UserStats(
        total_uploads=uploads_result.scalar(),
        total_favoritos=favoritos_result.scalar(),
        total_comentarios=comentarios_result.scalar(),
    )


@router.get("/", response_model=list[UserOut])
async def listar_utilizadores(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista todos os utilizadores (apenas admin)."""
    result = await db.execute(select(User).options(selectinload(User.role_rel)))
    return result.scalars().all()


# ─── PUT /me ─────────────────────────────────────────────────────────────────

@router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Atualiza o nome e/ou email de um utilizador (próprio ou admin)."""
    if current_user["sub"] != str(user_id) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Não tens permissão para editar este utilizador",
        )

    user = await _get_user_or_404(str(user_id), db)

    if body.email and body.email != user.email:
        result = await db.execute(select(User).where(User.email == body.email))
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email já está em uso",
            )
        user.email = body.email

    if body.nome is not None:
        user.nome = body.nome

    return user


# ─── PUT /me/password ────────────────────────────────────────────────────────


# ─── Solicitar Permissão (v2 — fluxo de aprovação) ───────────────────────────

@router.post("/me/solicitar-permissao", status_code=status.HTTP_201_CREATED)
async def solicitar_permissao(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Cria uma solicitação de permissão de realizador (estado='pendente')."""
    user_id = uuid.UUID(current_user["sub"])
    role_atual = current_user.get("role", "espectador")

    if role_atual in ("realizador", "admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Já tens permissão de realizador.",
        )

    user = await _get_user_or_404(str(user_id), db)

    # Verificar se já existe solicitação pendente
    result = await db.execute(
        select(SolicitacaoPermissao).where(
            SolicitacaoPermissao.utilizador_id == user_id,
            SolicitacaoPermissao.estado == "pendente",
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já tens uma solicitação pendente.",
        )

    # Verificar se existe solicitação rejeitada — obrigar a eliminar primeiro
    result = await db.execute(
        select(SolicitacaoPermissao).where(
            SolicitacaoPermissao.utilizador_id == user_id,
            SolicitacaoPermissao.estado == "rejeitado",
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já tens uma solicitação rejeitada. Elimina-a antes de criar uma nova.",
        )

    solicitacao = SolicitacaoPermissao(
        id=uuid.uuid4(),
        utilizador_id=user_id,
        estado="pendente",
    )
    db.add(solicitacao)

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=user_id,
        tipo_evento="permissao_solicitada",
        descricao=f"Utilizador {user.nome} ({user.email}) solicitou permissão de realizador.",
        dados_extras={"user_id": str(user_id), "email": user.email},
    )
    db.add(log)
    await db.commit()
    await db.refresh(solicitacao)

    return {
        "mensagem": "Solicitação enviada. Aguarda aprovação do administrador.",
        "solicitacao": SolicitacaoPermissaoOut.model_validate(solicitacao),
    }


@router.get("/me/solicitar-permissao")
async def obter_solicitacao(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Devolve a solicitação mais recente do utilizador ou null."""
    user_id = uuid.UUID(current_user["sub"])
    result = await db.execute(
        select(SolicitacaoPermissao)
        .where(SolicitacaoPermissao.utilizador_id == user_id)
        .order_by(SolicitacaoPermissao.criado_em.desc())
        .limit(1)
    )
    solicitacao = result.scalar_one_or_none()
    if not solicitacao:
        return {"solicitacao": None}
    return {
        "solicitacao": SolicitacaoPermissaoOut.model_validate(solicitacao),
    }


@router.delete("/me/solicitar-permissao")
async def eliminar_solicitacao(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Elimina a solicitação pendente ou rejeitada do utilizador."""
    user_id = uuid.UUID(current_user["sub"])
    result = await db.execute(
        select(SolicitacaoPermissao)
        .where(
            SolicitacaoPermissao.utilizador_id == user_id,
            SolicitacaoPermissao.estado.in_(["pendente", "rejeitado"]),
        )
        .limit(1)
    )
    solicitacao = result.scalar_one_or_none()
    if not solicitacao:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Não tens solicitações ativas.",
        )

    await db.delete(solicitacao)

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=user_id,
        tipo_evento="permissao_cancelada",
        descricao=f"Utilizador eliminou solicitação de permissão (estado anterior: {solicitacao.estado}).",
        dados_extras={"user_id": str(user_id), "estado_anterior": solicitacao.estado},
    )
    db.add(log)
    await db.commit()

    return {"mensagem": "Solicitação eliminada com sucesso."}


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(
    body: PasswordChange,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Altera a password do próprio utilizador."""
    user_id = uuid.UUID(current_user["sub"])
    user = await _get_user_or_404(str(user_id), db)

    if not verify_password(body.senha_atual, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Senha atual incorreta",
        )

    user.password_hash = hash_password(body.nova_senha)


@router.put("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    user_id: uuid.UUID,
    body: PasswordChange,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Altera a password de um utilizador (próprio ou admin)."""
    if current_user["sub"] != str(user_id) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Não tens permissão para alterar a password deste utilizador",
        )

    user = await _get_user_or_404(str(user_id), db)

    if not verify_password(body.senha_atual, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Senha atual incorreta",
        )

    user.password_hash = hash_password(body.nova_senha)
