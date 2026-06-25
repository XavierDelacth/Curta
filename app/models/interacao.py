import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class Visualizacao(Base):
    """Registo de visualização — anónimo ou autenticado, com percentagem e flag de contagem."""

    __tablename__ = "visualizacoes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    percentagem_assistida: Mapped[float] = mapped_column(Numeric(5, 2), default=0, nullable=False)
    segundos_assistidos: Mapped[float | None] = mapped_column(Float, default=0, nullable=True)
    contabilizada: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assistido_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    utilizador: Mapped["User | None"] = relationship("User", back_populates="visualizacoes")
    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="visualizacoes_rel")

    __table_args__ = (
        UniqueConstraint("utilizador_id", "curta_id", name="visualizacoes_utilizador_id_curta_id_key"),
        Index("idx_visualizacoes_curta", "curta_id"),
        Index("idx_visualizacoes_utilizador", "utilizador_id"),
    )


class Avaliacao(Base):
    """
    Like/dislike (ou reação) do utilizador a uma curta.

    UniqueConstraint garante que cada user só avalia uma curta uma única vez.
    """

    __tablename__ = "avaliacoes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    tipo: Mapped[str] = mapped_column(String, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, onupdate=utcnow, nullable=True)
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    utilizador: Mapped["User"] = relationship("User", back_populates="avaliacoes")
    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="avaliacoes")

    __table_args__ = (
        UniqueConstraint("utilizador_id", "curta_id", name="avaliacoes_utilizador_id_curta_id_key"),
        Index("idx_avaliacoes_curta", "curta_id"),
    )


class Comentario(Base):
    """Comentário textual numa curta — com soft delete (eliminado_em) em vez de remoção real."""

    __tablename__ = "comentarios"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    conteudo: Mapped[str] = mapped_column(Text, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, onupdate=utcnow, nullable=True)
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    utilizador: Mapped["User"] = relationship("User", back_populates="comentarios")
    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="comentarios")

    __table_args__ = (
        Index("idx_comentarios_curta", "curta_id"),
        Index("idx_comentarios_utilizador", "utilizador_id"),
    )


class Favorito(Base):
    """
    Marcar curta como favorita.

    UniqueConstraint impede duplicados — um user não pode favoritar a mesma curta duas vezes.
    """

    __tablename__ = "favoritos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    adicionado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    utilizador: Mapped["User"] = relationship("User", back_populates="favoritos")
    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="favoritos")

    __table_args__ = (
        UniqueConstraint("utilizador_id", "curta_id", name="favoritos_utilizador_id_curta_id_key"),
        Index("idx_favoritos_utilizador", "utilizador_id"),
    )


class Download(Base):
    """Registo de download de uma curta — suporta soft delete com eliminado_em."""

    __tablename__ = "downloads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    path_local: Mapped[str | None] = mapped_column(String, nullable=True)
    descarregado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    eliminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    utilizador: Mapped["User"] = relationship("User", back_populates="downloads")
    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="downloads_rel")

    __table_args__ = (
        Index("idx_downloads_curta", "curta_id"),
        Index("idx_downloads_utilizador", "utilizador_id"),
    )
