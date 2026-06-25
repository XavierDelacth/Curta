import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class User(Base):
    """Utilizador da plataforma — pode ser espectador, realizador ou admin."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("roles.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ativo", nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, onupdate=utcnow, nullable=True)

    # Relações — cascade delete-orphan para limpar dados do user se for removido
    role_rel: Mapped["Role"] = relationship("Role", back_populates="utilizadores")
    curtas: Mapped[list["CurtaMetragem"]] = relationship("CurtaMetragem", back_populates="autor", cascade="all, delete-orphan")
    visualizacoes: Mapped[list["Visualizacao"]] = relationship("Visualizacao", back_populates="utilizador", cascade="all, delete-orphan")
    logs: Mapped[list["SystemLog"]] = relationship("SystemLog", back_populates="utilizador", cascade="all, delete-orphan")
    access_tokens: Mapped[list["AccessToken"]] = relationship("AccessToken", back_populates="utilizador", cascade="all, delete-orphan")
    avaliacoes: Mapped[list["Avaliacao"]] = relationship("Avaliacao", back_populates="utilizador", cascade="all, delete-orphan")
    comentarios: Mapped[list["Comentario"]] = relationship("Comentario", back_populates="utilizador", cascade="all, delete-orphan")
    favoritos: Mapped[list["Favorito"]] = relationship("Favorito", back_populates="utilizador", cascade="all, delete-orphan")
    downloads: Mapped[list["Download"]] = relationship("Download", back_populates="utilizador", cascade="all, delete-orphan")
    lives: Mapped[list["LiveStream"]] = relationship("LiveStream", back_populates="criador", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_users_email", "email"),
        Index("idx_users_status", "status"),
    )


class AccessToken(Base):
    """Token JWT ativo — permite ao utilizador autenticar-se sem enviar credenciais."""

    __tablename__ = "access_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    utilizador: Mapped["User"] = relationship("User", back_populates="access_tokens")

    __table_args__ = (
        Index("idx_access_tokens_expira", "expira_em"),
        Index("idx_access_tokens_utilizador", "utilizador_id"),
    )


class RecuperacaoPassword(Base):
    """Pedido de reset de password — token temporário com validade e flag de uso."""

    __tablename__ = "recuperacao_password"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    utilizador_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    usado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    __table_args__ = (
        Index("idx_recup_password_token", "token"),
        Index("idx_recup_password_utiliz", "utilizador_id"),
    )
