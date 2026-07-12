import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class CurtaMetragem(Base):
    """Entidade principal — uma curta-metragem com metadados, ficheiros e interações."""

    __tablename__ = "curtas_metragens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    autor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)
    descricao: Mapped[str] = mapped_column(Text, nullable=False)
    categoria_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("categorias.id"), nullable=False)
    video_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    capa_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    capa_importada_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    curta_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="rascunho", nullable=False)
    visualizacoes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    certificate_serial: Mapped[str | None] = mapped_column(String(64), nullable=True)
    publicado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, onupdate=utcnow, nullable=True)

    # Relações
    autor: Mapped["User"] = relationship("User", back_populates="curtas")
    categoria: Mapped["Categoria"] = relationship("Categoria", back_populates="curtas")
    media_assets: Mapped[list["MediaAsset"]] = relationship("MediaAsset", back_populates="curta", cascade="all, delete-orphan")
    streaming_variantes: Mapped[list["StreamingVariante"]] = relationship("StreamingVariante", back_populates="curta", cascade="all, delete-orphan")
    visualizacoes_rel: Mapped[list["Visualizacao"]] = relationship("Visualizacao", back_populates="curta", cascade="all, delete-orphan")
    avaliacoes: Mapped[list["Avaliacao"]] = relationship("Avaliacao", back_populates="curta", cascade="all, delete-orphan")
    comentarios: Mapped[list["Comentario"]] = relationship("Comentario", back_populates="curta", cascade="all, delete-orphan")
    favoritos: Mapped[list["Favorito"]] = relationship("Favorito", back_populates="curta", cascade="all, delete-orphan")
    downloads_rel: Mapped[list["Download"]] = relationship("Download", back_populates="curta", cascade="all, delete-orphan")
    tags: Mapped[list["Tag"]] = relationship("Tag", secondary="curta_tags", back_populates="curtas")

    @property
    def total_gostos(self) -> int:
        return sum(1 for a in self.avaliacoes if a.tipo == 'gosto')

    @property
    def total_nao_gostos(self) -> int:
        return sum(1 for a in self.avaliacoes if a.tipo == 'nao_gosto')

    @property
    def stream_url(self) -> str | None:
        if not self.id:
            return None
        if self.video_path and self.video_path.startswith("http"):
            return self.video_path
        return f"/api/v1/streaming/{self.id}/stream"

    @property
    def hls_url(self) -> str | None:
        if not self.id:
            return None
        return f"/api/v1/streaming/{self.id}/master.m3u8"

    __table_args__ = (
        Index("idx_curtas_autor", "autor_id"),
        Index("idx_curtas_categoria", "categoria_id"),
        Index("idx_curtas_titulo", "titulo"),
        Index("idx_curtas_publicado", publicado_em.desc()),
        Index("idx_curtas_status", "status"),
    )


class Tag(Base):
    """Tags livres para descrever conteúdo das curtas (ex: "suspense", "premiado")."""

    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String, unique=True, nullable=False)

    # Relação N:N com curtas via tabela pivot curta_tags
    curtas: Mapped[list["CurtaMetragem"]] = relationship("CurtaMetragem", secondary="curta_tags", back_populates="tags")


class CurtaTag(Base):
    """Tabela pivot N:N entre curtas_metragens e tags."""

    __tablename__ = "curta_tags"

    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class MediaAsset(Base):
    """
    Ficheiros de media associados a uma curta (original + comprimido).

    Regista métricas de compressão: tamanhos, taxa e tempo de processamento.
    """

    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    tipo: Mapped[str] = mapped_column(String, nullable=False)
    path_original: Mapped[str] = mapped_column(String, nullable=False)
    path_comprimido: Mapped[str | None] = mapped_column(String, nullable=True)
    tamanho_original: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tamanho_comprimido: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    taxa_compressao: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    tempo_processamento_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualidade_ssim: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    formato: Mapped[str] = mapped_column(String, nullable=False)
    estado: Mapped[str] = mapped_column(String, default="concluido", nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="media_assets")

    __table_args__ = (
        Index("idx_media_assets_curta", "curta_id"),
        Index("idx_media_assets_estado", "estado"),
    )


class StreamingVariante(Base):
    """
    Versão adaptativa para streaming HLS/DASH.

    Cada variante tem uma resolução e bitrate específicos, apontando para o manifesto.
    """

    __tablename__ = "streaming_variantes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    curta_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False)
    resolucao: Mapped[str] = mapped_column(String, nullable=False)
    bitrate_kbps: Mapped[int] = mapped_column(Integer, nullable=False)
    path_manifest: Mapped[str] = mapped_column(String, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    curta: Mapped["CurtaMetragem"] = relationship("CurtaMetragem", back_populates="streaming_variantes")

    __table_args__ = (
        Index("idx_streaming_curta", "curta_id"),
    )
