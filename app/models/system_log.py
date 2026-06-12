import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class SystemLog(Base):
    """
    Auditoria — regista eventos importantes do sistema (logins, ações admin, erros, etc.).

    NOTA: O campo 'metadata' usa JSONB em PostgreSQL e JSON em SQLite para compatibilidade.
    O IP usa INET em PostgreSQL e String(45) em SQLite pelo mesmo motivo.
    """

    __tablename__ = "system_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    tipo_evento: Mapped[str] = mapped_column(String(100), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    dados_extras: Mapped[dict | None] = mapped_column("metadata", JSONB().with_variant(JSON(), "sqlite"), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET().with_variant(String(45), "sqlite"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    utilizador: Mapped["User | None"] = relationship("User", back_populates="logs")

    __table_args__ = (
        Index("idx_logs_tipo_evento", "tipo_evento"),
        Index("idx_logs_utilizador", "utilizador_id"),
        Index("idx_logs_ip", "ip_address"),
        Index("idx_logs_criado_em", criado_em.desc()),
    )
