import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class Categoria(Base):
    """Categorias temáticas para classificar as curtas-metragens (ex: Drama, Comédia, Terror)."""

    __tablename__ = "categorias"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    # Uma categoria pode ter várias curtas associadas
    curtas: Mapped[list["CurtaMetragem"]] = relationship("CurtaMetragem", back_populates="categoria")
