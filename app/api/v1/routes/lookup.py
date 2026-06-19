from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.models import Categoria, Role
from app.schemas.schemas import CategoriaOut, RoleOut

router = APIRouter()


@router.get("/roles", response_model=list[RoleOut])
async def listar_roles(db: AsyncSession = Depends(get_db)):
    """Lista todos os papéis (roles) do sistema."""
    result = await db.execute(select(Role))
    return result.scalars().all()


@router.get("/categorias", response_model=list[CategoriaOut])
async def listar_categorias(db: AsyncSession = Depends(get_db)):
    """Lista todas as categorias disponíveis."""
    result = await db.execute(select(Categoria))
    return result.scalars().all()
