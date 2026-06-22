from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models import CurtaMetragem
from app.schemas.schemas import CurtaOut

router = APIRouter()


@router.get("/feed", response_model=dict)
async def get_feed(db: AsyncSession = Depends(get_db)):
    destaques = await db.execute(
        select(CurtaMetragem)
        .where(CurtaMetragem.status == "publicado")
        .options(
            selectinload(CurtaMetragem.media_assets),
            selectinload(CurtaMetragem.streaming_variantes),
            selectinload(CurtaMetragem.avaliacoes),
        )
        .order_by(CurtaMetragem.publicado_em.desc().nullslast())
        .limit(5)
    )
    populares = await db.execute(
        select(CurtaMetragem)
        .where(CurtaMetragem.status == "publicado")
        .options(
            selectinload(CurtaMetragem.media_assets),
            selectinload(CurtaMetragem.streaming_variantes),
            selectinload(CurtaMetragem.avaliacoes),
        )
        .order_by(CurtaMetragem.visualizacoes.desc())
        .limit(10)
    )
    return {
        "destaques": [CurtaOut.model_validate(c) for c in destaques.scalars().all()],
        "populares": [CurtaOut.model_validate(c) for c in populares.scalars().all()],
    }
