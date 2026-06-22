import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import get_current_user, get_current_user_optional
from app.db.database import get_db
from app.models import Avaliacao, Comentario, CurtaMetragem, Favorito
from app.schemas.schemas import (
    AvaliacaoCreate,
    AvaliacaoOut,
    AvaliacaoSummary,
    ComentarioCreate,
    ComentarioOut,
    FavoritoOut,
)

router = APIRouter()
logger = get_logger(__name__)


async def _get_curta_or_404(curta_id: uuid.UUID, db: AsyncSession) -> CurtaMetragem:
    """Busca curta por ID. Lança 404 se não existir."""
    result = await db.execute(select(CurtaMetragem).where(CurtaMetragem.id == curta_id))
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")
    return curta


AVAILABLE_TIPOS = ("gosto", "nao_gosto")


# ─── Avaliações ──────────────────────────────────────────────────────────────


@router.post("/{curta_id}/avaliacao", response_model=AvaliacaoOut)
async def avaliar_curta(
    curta_id: uuid.UUID,
    body: AvaliacaoCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Atribui ou altera uma avaliação (gosto/nao_gosto) numa curta."""
    await _get_curta_or_404(curta_id, db)

    if body.tipo not in AVAILABLE_TIPOS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Tipo inválido. Aceite: {', '.join(AVAILABLE_TIPOS)}",
        )

    utilizador_id = uuid.UUID(current_user["sub"])

    result = await db.execute(
        select(Avaliacao).where(
            Avaliacao.utilizador_id == utilizador_id,
            Avaliacao.curta_id == curta_id,
        )
    )
    avaliacao = result.scalar_one_or_none()

    if avaliacao:
        if avaliacao.tipo == body.tipo:
            return avaliacao
        avaliacao.tipo = body.tipo
        avaliacao.atualizado_em = datetime.now(timezone.utc)
    else:
        avaliacao = Avaliacao(
            id=uuid.uuid4(),
            utilizador_id=utilizador_id,
            curta_id=curta_id,
            tipo=body.tipo,
        )
        db.add(avaliacao)

    await db.flush()
    logger.info("Avaliação: %s -> %s em %s", utilizador_id, body.tipo, curta_id)
    return avaliacao


@router.get("/{curta_id}/avaliacoes", response_model=AvaliacaoSummary)
async def obter_avaliacoes(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Retorna o sumário de avaliações (total gostos, não gostos e avaliação do utilizador, se autenticado)."""
    await _get_curta_or_404(curta_id, db)

    result = await db.execute(
        select(
            func.count().filter(Avaliacao.tipo == "gosto").label("gostos"),
            func.count().filter(Avaliacao.tipo == "nao_gosto").label("nao_gostos"),
        ).where(Avaliacao.curta_id == curta_id)
    )
    row = result.one()

    user_tipo = None
    if current_user:
        utilizador_id = uuid.UUID(current_user["sub"])
        result = await db.execute(
            select(Avaliacao.tipo).where(
                Avaliacao.utilizador_id == utilizador_id,
                Avaliacao.curta_id == curta_id,
            )
        )
        user_tipo = result.scalar_one_or_none()

    return AvaliacaoSummary(
        total_gostos=row.gostos,
        total_nao_gostos=row.nao_gostos,
        avaliacao_utilizador=user_tipo,
    )


# ─── Comentários ─────────────────────────────────────────────────────────────


@router.post("/{curta_id}/comentarios", response_model=ComentarioOut, status_code=status.HTTP_201_CREATED)
async def criar_comentario(
    curta_id: uuid.UUID,
    body: ComentarioCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Adiciona um comentário a uma curta."""
    await _get_curta_or_404(curta_id, db)

    comentario = Comentario(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(current_user["sub"]),
        curta_id=curta_id,
        conteudo=body.conteudo,
    )
    db.add(comentario)
    await db.flush()
    return comentario


@router.get("/{curta_id}/comentarios", response_model=list[ComentarioOut])
async def listar_comentarios(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Lista os comentários ativos (não eliminados) de uma curta."""
    await _get_curta_or_404(curta_id, db)

    result = await db.execute(
        select(Comentario)
        .where(Comentario.curta_id == curta_id, Comentario.eliminado_em.is_(None))
        .order_by(Comentario.criado_em.desc())
    )
    return result.scalars().all()


@router.delete("/{curta_id}/comentarios/{comentario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def eliminar_comentario(
    curta_id: uuid.UUID,
    comentario_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Elimina (soft-delete) um comentário. Apenas o autor ou admin."""
    await _get_curta_or_404(curta_id, db)

    result = await db.execute(
        select(Comentario).where(
            Comentario.id == comentario_id,
            Comentario.curta_id == curta_id,
        )
    )
    comentario = result.scalar_one_or_none()
    if not comentario:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comentário não encontrado")

    utilizador_id = uuid.UUID(current_user["sub"])
    if comentario.utilizador_id != utilizador_id and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o autor ou administrador pode eliminar este comentário",
        )

    comentario.eliminado_em = datetime.now(timezone.utc)
    await db.flush()


# ─── Favoritos ──────────────────────────────────────────────────────────────


@router.post("/{curta_id}/favoritos", response_model=FavoritoOut, status_code=status.HTTP_201_CREATED)
async def adicionar_favorito(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Adiciona uma curta aos favoritos do utilizador."""
    await _get_curta_or_404(curta_id, db)

    utilizador_id = uuid.UUID(current_user["sub"])

    result = await db.execute(
        select(Favorito).where(
            Favorito.utilizador_id == utilizador_id,
            Favorito.curta_id == curta_id,
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Curta já está nos favoritos",
        )

    favorito = Favorito(
        id=uuid.uuid4(),
        utilizador_id=utilizador_id,
        curta_id=curta_id,
    )
    db.add(favorito)
    await db.flush()
    return favorito


@router.delete("/{curta_id}/favoritos", status_code=status.HTTP_204_NO_CONTENT)
async def remover_favorito(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Remove uma curta dos favoritos do utilizador."""
    utilizador_id = uuid.UUID(current_user["sub"])
    result = await db.execute(
        select(Favorito).where(
            Favorito.utilizador_id == utilizador_id,
            Favorito.curta_id == curta_id,
        )
    )
    favorito = result.scalar_one_or_none()
    if not favorito:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Favorito não encontrado")
    await db.delete(favorito)


@router.get("/favoritos", response_model=list[FavoritoOut])
async def listar_favoritos(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Lista as curtas favoritas do utilizador autenticado."""
    result = await db.execute(
        select(Favorito)
        .where(Favorito.utilizador_id == uuid.UUID(current_user["sub"]))
        .order_by(Favorito.adicionado_em.desc())
    )
    return result.scalars().all()
