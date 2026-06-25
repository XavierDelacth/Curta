import uuid
from datetime import datetime, timezone

import datetime as dt_mod

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.core.security import require_admin
from app.db.database import get_db
from app.models import (
    Avaliacao, Comentario, CurtaMetragem, Download, Permission,
    Role, RolePermission, SolicitacaoPermissao, SystemLog, User, Visualizacao,
)
from app.schemas.schemas import (
    DashboardStats, LogFilterParams, PermissionCreate, PermissionOut,
    RejeitarMotivo, RoleCreate, RoleOut, RolePermissionUpdate,
    SolicitacaoAdminOut, SystemLogOut, UserOut,
)

router = APIRouter()
logger = get_logger(__name__)


# ─── Solicitações de Permissão ──────────────────────────────────────────────

@router.get("/solicitacoes")
async def listar_solicitacoes(
    estado: str = Query("pendente", alias="estado"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista solicitações de permissão com filtro de estado."""
    query = select(
        SolicitacaoPermissao,
        User.nome,
        User.email,
    ).join(User, SolicitacaoPermissao.utilizador_id == User.id)

    if estado and estado != "todos":
        query = query.where(SolicitacaoPermissao.estado == estado)

    query = query.order_by(SolicitacaoPermissao.criado_em.desc())
    result = await db.execute(query)
    rows = result.all()

    solicitacoes = [
        SolicitacaoAdminOut(
            id=row.SolicitacaoPermissao.id,
            estado=row.SolicitacaoPermissao.estado,
            criado_em=row.SolicitacaoPermissao.criado_em,
            respondido_em=row.SolicitacaoPermissao.respondido_em,
            motivo_rejeicao=row.SolicitacaoPermissao.motivo_rejeicao,
            utilizador_id=row.SolicitacaoPermissao.utilizador_id,
            utilizador_nome=row.nome,
            utilizador_email=row.email,
        )
        for row in rows
    ]

    return {"solicitacoes": solicitacoes, "total": len(solicitacoes)}


@router.put("/solicitacoes/{solicitacao_id}/aprovar")
async def aprovar_solicitacao(
    solicitacao_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Aprova uma solicitação pendente e promove o utilizador a realizador."""
    admin_id = uuid.UUID(current_user["sub"])

    result = await db.execute(
        select(SolicitacaoPermissao)
        .where(SolicitacaoPermissao.id == solicitacao_id)
    )
    solicitacao = result.scalar_one_or_none()
    if not solicitacao:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Solicitação não encontrada")

    if solicitacao.estado != "pendente":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta solicitação já foi respondida.",
        )

    # Buscar utilizador
    result = await db.execute(
        select(User).where(User.id == solicitacao.utilizador_id)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilizador não encontrado")

    # Buscar role realizador
    result = await db.execute(select(Role).where(Role.nome == "realizador"))
    role_realizador = result.scalar_one_or_none()
    if not role_realizador:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Role 'realizador' não encontrada")

    # Atualizar solicitação
    solicitacao.estado = "aceite"
    solicitacao.respondido_em = dt_mod.datetime.now(timezone.utc)
    solicitacao.respondido_por = admin_id

    # Alterar role do utilizador
    user.role_id = role_realizador.id

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=admin_id,
        tipo_evento="permissao_aprovada",
        descricao=f"Solicitação de {user.nome} ({user.email}) aprovada. Utilizador promovido a realizador.",
        dados_extras={"user_id": str(user.id), "admin_id": str(admin_id), "email": user.email},
    )
    db.add(log)
    await db.commit()

    logger.info("Solicitação %s aprovada — user %s promovido a realizador", solicitacao_id, user.id)
    return {"mensagem": "Solicitação aprovada. Utilizador promovido a realizador."}


@router.put("/solicitacoes/{solicitacao_id}/rejeitar")
async def rejeitar_solicitacao(
    solicitacao_id: uuid.UUID,
    body: RejeitarMotivo = RejeitarMotivo(motivo=None),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Rejeita uma solicitação pendente (não altera a role do utilizador)."""
    admin_id = uuid.UUID(current_user["sub"])

    result = await db.execute(
        select(SolicitacaoPermissao)
        .where(SolicitacaoPermissao.id == solicitacao_id)
    )
    solicitacao = result.scalar_one_or_none()
    if not solicitacao:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Solicitação não encontrada")

    if solicitacao.estado != "pendente":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta solicitação já foi respondida.",
        )

    result = await db.execute(
        select(User).where(User.id == solicitacao.utilizador_id)
    )
    user = result.scalar_one_or_none()

    solicitacao.estado = "rejeitado"
    solicitacao.respondido_em = dt_mod.datetime.now(timezone.utc)
    solicitacao.respondido_por = admin_id
    solicitacao.motivo_rejeicao = body.motivo or "Solicitação não aprovada."

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=admin_id,
        tipo_evento="permissao_rejeitada",
        descricao=f"Solicitação de {user.nome} ({user.email}) rejeitada.",
        dados_extras={
            "user_id": str(solicitacao.utilizador_id),
            "admin_id": str(admin_id),
            "motivo": solicitacao.motivo_rejeicao,
        },
    )
    db.add(log)
    await db.commit()

    logger.info("Solicitação %s rejeitada", solicitacao_id)
    return {"mensagem": "Solicitação rejeitada."}


# ─── Utilizadores (RF49, RF50) ──────────────────────────────────────────────

@router.get("/utilizadores", response_model=list[UserOut])
async def listar_utilizadores(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista todos os utilizadores registados (apenas admin)."""
    result = await db.execute(select(User).options(selectinload(User.role_rel)))
    return result.scalars().all()


@router.put("/utilizadores/{utilizador_id}/bloquear", response_model=UserOut)
async def bloquear_utilizador(
    utilizador_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Bloqueia um utilizador, impedindo-o de autenticar-se."""
    result = await db.execute(
        select(User).where(User.id == utilizador_id)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilizador não encontrado")

    if str(user.id) == current_user["sub"]:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Não pode bloquear-se a si próprio")

    if user.status == "bloqueado":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Utilizador já está bloqueado")

    user.status = "bloqueado"

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(current_user["sub"]),
        tipo_evento="utilizador_bloqueado",
        descricao=f"Utilizador '{user.email}' ({user.id}) bloqueado",
        dados_extras={"utilizador_id": str(user.id), "email": user.email},
    )
    db.add(log)
    await db.flush()
    logger.info("Utilizador %s bloqueado", user.id)
    return user


@router.put("/utilizadores/{utilizador_id}/desbloquear", response_model=UserOut)
async def desbloquear_utilizador(
    utilizador_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Reativa um utilizador previamente bloqueado."""
    result = await db.execute(
        select(User).where(User.id == utilizador_id)
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilizador não encontrado")

    if user.status == "ativo":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Utilizador já está ativo")

    user.status = "ativo"

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(current_user["sub"]),
        tipo_evento="utilizador_desbloqueado",
        descricao=f"Utilizador '{user.email}' ({user.id}) desbloqueado",
        dados_extras={"utilizador_id": str(user.id), "email": user.email},
    )
    db.add(log)
    await db.flush()
    logger.info("Utilizador %s desbloqueado", user.id)
    return user


# ─── Curtas (RF51, RF52) ────────────────────────────────────────────────────

@router.delete("/curtas/{curta_id}", status_code=status.HTTP_204_NO_CONTENT)
async def eliminar_curta_admin(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Elimina qualquer curta-metragem (acção administrativa)."""
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    await db.delete(curta)

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(current_user["sub"]),
        tipo_evento="curta_eliminada_admin",
        descricao=f"Curta '{curta.titulo}' ({curta_id}) eliminada",
        dados_extras={"curta_id": str(curta_id), "titulo": curta.titulo},
    )
    db.add(log)
    await db.flush()
    logger.info("Curta %s eliminada", curta_id)


# ─── Papéis / Permissões (RF53) ─────────────────────────────────────────────

@router.get("/papeis", response_model=list[RoleOut])
async def listar_papeis(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista todos os papéis (roles) do sistema."""
    result = await db.execute(select(Role))
    return result.scalars().all()


@router.post("/papeis", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
async def criar_papel(
    body: RoleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Cria um novo papel (role) no sistema."""
    result = await db.execute(select(Role).where(Role.nome == body.nome))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Papel já existe")

    role = Role(
        id=uuid.uuid4(),
        nome=body.nome,
        descricao=body.descricao,
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(role)
    await db.flush()
    logger.info("Papel '%s' criado", body.nome)
    return role


@router.get("/permissoes", response_model=list[PermissionOut])
async def listar_permissoes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista todas as permissões disponíveis no sistema."""
    result = await db.execute(select(Permission))
    return result.scalars().all()


@router.post("/permissoes", response_model=PermissionOut, status_code=status.HTTP_201_CREATED)
async def criar_permissao(
    body: PermissionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Cria uma nova permissão atómica (recurso + acção)."""
    result = await db.execute(
        select(Permission).where(
            Permission.recurso == body.recurso,
            Permission.acao == body.acao,
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Permissão já existe")

    permission = Permission(
        id=uuid.uuid4(),
        recurso=body.recurso,
        acao=body.acao,
    )
    db.add(permission)
    await db.flush()
    logger.info("Permissão '%s:%s' criada", body.recurso, body.acao)
    return permission


@router.get("/papeis/{role_id}/permissoes", response_model=list[PermissionOut])
async def listar_permissoes_do_papel(
    role_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista as permissões atribuídas a um papel específico."""
    result = await db.execute(
        select(Role).where(Role.id == role_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Papel não encontrado")

    result = await db.execute(
        select(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    )
    return result.scalars().all()


@router.put("/papeis/{role_id}/permissoes", response_model=list[PermissionOut])
async def atribuir_permissoes_ao_papel(
    role_id: uuid.UUID,
    body: RolePermissionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Substitui todas as permissões de um papel pelas indicadas."""
    result = await db.execute(select(Role).where(Role.id == role_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Papel não encontrado")

    await db.execute(
        RolePermission.__table__.delete().where(RolePermission.role_id == role_id)
    )

    for perm_id in body.permission_ids:
        db.add(RolePermission(role_id=role_id, permission_id=perm_id))

    await db.flush()
    logger.info("Permissões atualizadas para o papel %s", role_id)

    result = await db.execute(
        select(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    )
    return result.scalars().all()


# ─── Logs (RF54, RF55) ──────────────────────────────────────────────────────

@router.get("/logs", response_model=list[SystemLogOut])
async def listar_logs(
    utilizador_id: uuid.UUID | None = Query(None, alias="utilizador_id"),
    tipo_evento: str | None = Query(None, alias="tipo_evento"),
    data_inicio: datetime | None = Query(None, alias="data_inicio"),
    data_fim: datetime | None = Query(None, alias="data_fim"),
    limite: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista os logs de atividade com filtros opcionais (utilizador, tipo, data)."""
    query = select(SystemLog).order_by(SystemLog.criado_em.desc())

    if utilizador_id:
        query = query.where(SystemLog.utilizador_id == utilizador_id)
    if tipo_evento:
        query = query.where(SystemLog.tipo_evento == tipo_evento)
    if data_inicio:
        query = query.where(SystemLog.criado_em >= data_inicio)
    if data_fim:
        query = query.where(SystemLog.criado_em <= data_fim)

    query = query.offset(offset).limit(limite)
    result = await db.execute(query)
    return result.scalars().all()


# ─── Dashboard / Estatísticas (RF56–RF61) ──────────────────────────────────

@router.get("/dashboard", response_model=DashboardStats)
async def dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Retorna estatísticas gerais do sistema para o dashboard administrativo."""
    total_utilizadores = await db.scalar(select(func.count(User.id)))
    total_curtas = await db.scalar(select(func.count(CurtaMetragem.id)))
    total_visualizacoes = await db.scalar(select(func.count(Visualizacao.id)))
    total_downloads = await db.scalar(select(func.count(Download.id)))
    total_gostos = await db.scalar(
        select(func.count(Avaliacao.id)).where(Avaliacao.tipo == "gosto")
    )
    total_nao_gostos = await db.scalar(
        select(func.count(Avaliacao.id)).where(Avaliacao.tipo == "nao_gosto")
    )
    total_comentarios = await db.scalar(select(func.count(Comentario.id)))
    utilizadores_ativos = await db.scalar(
        select(func.count(User.id)).where(User.status == "ativo")
    )
    utilizadores_bloqueados = await db.scalar(
        select(func.count(User.id)).where(User.status == "bloqueado")
    )
    curtas_publicadas = await db.scalar(
        select(func.count(CurtaMetragem.id)).where(CurtaMetragem.status == "publicado")
    )
    curtas_rascunho = await db.scalar(
        select(func.count(CurtaMetragem.id)).where(CurtaMetragem.status == "rascunho")
    )

    return DashboardStats(
        total_utilizadores=total_utilizadores or 0,
        total_curtas=total_curtas or 0,
        total_visualizacoes=total_visualizacoes or 0,
        total_downloads=total_downloads or 0,
        total_gostos=total_gostos or 0,
        total_nao_gostos=total_nao_gostos or 0,
        total_comentarios=total_comentarios or 0,
        utilizadores_ativos=utilizadores_ativos or 0,
        utilizadores_bloqueados=utilizadores_bloqueados or 0,
        curtas_publicadas=curtas_publicadas or 0,
        curtas_rascunho=curtas_rascunho or 0,
    )
