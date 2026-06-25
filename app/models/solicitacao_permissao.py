import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class SolicitacaoPermissao(Base):
    __tablename__ = "solicitacoes_permissao"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    estado: Mapped[str] = mapped_column(String(20), default="pendente", nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    respondido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    respondido_por: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    motivo_rejeicao: Mapped[str | None] = mapped_column(Text, nullable=True)

    utilizador: Mapped["User"] = relationship("User", foreign_keys=[utilizador_id])  # noqa: F821
    admin: Mapped["User | None"] = relationship("User", foreign_keys=[respondido_por])  # noqa: F821

    __table_args__ = (
        CheckConstraint("estado IN ('pendente', 'aceite', 'rejeitado')", name="chk_estado"),
    )
