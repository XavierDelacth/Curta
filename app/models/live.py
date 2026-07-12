import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class LiveStream(Base):
    """Transmissão ao vivo — criada pelo realizador, removida ao terminar (sem persistência permanente)."""

    __tablename__ = "live_streams"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    criador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)
    descricao: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ativa", nullable=False)  # ativa | pausada | terminada
    source: Mapped[str] = mapped_column(String(20), default="rtmp", nullable=False)  # rtmp | browser | whip
    rtmp_url: Mapped[str] = mapped_column(String(500), nullable=False)
    hls_url: Mapped[str] = mapped_column(String(500), nullable=False)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    terminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_chunk_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    criador: Mapped["User"] = relationship("User", back_populates="lives")  # noqa: F821

    @property
    def criador_nome(self) -> str:
        return self.criador.nome if self.criador else ""

    __table_args__ = (
        Index("idx_live_status", "status"),
        Index("idx_live_criador", "criador_id"),
    )
