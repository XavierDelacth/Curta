import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.core.security import require_admin
from app.db.database import get_db
from app.models import CurtaMetragem, SystemLog, User
from app.schemas.schemas import UserOut

router = APIRouter()
logger = get_logger(__name__)


@router.get("/utilizadores", response_model=list[UserOut])
async def listar_utilizadores(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    result = await db.execute(select(User).options(selectinload(User.role_rel)))
    return result.scalars().all()


@router.delete("/curtas/{curta_id}", status_code=status.HTTP_204_NO_CONTENT)
async def eliminar_curta_admin(
    curta_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    result = await db.execute(
        select(CurtaMetragem).where(CurtaMetragem.id == curta_id)
    )
    curta = result.scalar_one_or_none()
    if not curta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Curta não encontrada")

    await db.delete(curta)

    log = SystemLog(
        id=uuid.uuid4(),
        utilizador_id=uuid.UUID(admin["sub"]),
        tipo_evento="curta_eliminada_admin",
        descricao=f"Admin eliminou curta '{curta.titulo}' ({curta_id})",
        dados_extras={"curta_id": str(curta_id), "titulo": curta.titulo},
    )
    db.add(log)
    logger.info("Admin %s eliminou curta %s", admin["sub"], curta_id)
