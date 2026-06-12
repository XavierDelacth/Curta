"""initial — schema completo da plataforma CurtaStream

Revision ID: 922833646689
Revises:
Create Date: 2026-06-10 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "922833646689"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "categorias",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nome", sa.String(), unique=True, nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("recurso", sa.String(), nullable=False),
        sa.Column("acao", sa.String(), nullable=False),
        sa.UniqueConstraint("recurso", "acao", name="permissions_recurso_acao_key"),
    )
    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nome", sa.String(), unique=True, nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "tags",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nome", sa.String(), unique=True, nullable=False),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), unique=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ativo"),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_users_email", "users", ["email"])
    op.create_index("idx_users_status", "users", ["status"])
    op.create_table(
        "access_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.Text(), unique=True, nullable=False),
        sa.Column("expira_em", sa.DateTime(), nullable=False),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_access_tokens_expira", "access_tokens", ["expira_em"])
    op.create_index("idx_access_tokens_utilizador", "access_tokens", ["utilizador_id"])
    op.create_table(
        "recuperacao_password",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(), unique=True, nullable=False),
        sa.Column("expira_em", sa.DateTime(), nullable=False),
        sa.Column("usado", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_recup_password_token", "recuperacao_password", ["token"])
    op.create_index("idx_recup_password_utiliz", "recuperacao_password", ["utilizador_id"])
    op.create_table(
        "curtas_metragens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("autor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=False),
        sa.Column("categoria_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("categorias.id"), nullable=False),
        sa.Column("video_path", sa.String(500), nullable=True),
        sa.Column("capa_path", sa.String(500), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="rascunho"),
        sa.Column("visualizacoes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("publicado_em", sa.DateTime(), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_curtas_autor", "curtas_metragens", ["autor_id"])
    op.create_index("idx_curtas_categoria", "curtas_metragens", ["categoria_id"])
    op.create_index("idx_curtas_publicado", "curtas_metragens", [sa.text("publicado_em DESC")])
    op.create_index("idx_curtas_status", "curtas_metragens", ["status"])
    op.create_table(
        "curta_tags",
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "media_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("path_original", sa.String(), nullable=False),
        sa.Column("path_comprimido", sa.String(), nullable=True),
        sa.Column("tamanho_original", sa.BigInteger(), nullable=False),
        sa.Column("tamanho_comprimido", sa.BigInteger(), nullable=True),
        sa.Column("taxa_compressao", sa.Numeric(5, 2), nullable=True),
        sa.Column("tempo_processamento_ms", sa.Integer(), nullable=True),
        sa.Column("formato", sa.String(), nullable=False),
        sa.Column("estado", sa.String(), nullable=False, server_default="concluido"),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_media_assets_curta", "media_assets", ["curta_id"])
    op.create_index("idx_media_assets_estado", "media_assets", ["estado"])
    op.create_table(
        "streaming_variantes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resolucao", sa.String(), nullable=False),
        sa.Column("bitrate_kbps", sa.Integer(), nullable=False),
        sa.Column("path_manifest", sa.String(), nullable=False),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_streaming_curta", "streaming_variantes", ["curta_id"])
    op.create_table(
        "visualizacoes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("percentagem_assistida", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("contabilizada", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("assistido_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_visualizacoes_curta", "visualizacoes", ["curta_id"])
    op.create_index("idx_visualizacoes_utilizador", "visualizacoes", ["utilizador_id"])
    op.create_table(
        "avaliacoes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("utilizador_id", "curta_id", name="avaliacoes_utilizador_id_curta_id_key"),
    )
    op.create_index("idx_avaliacoes_curta", "avaliacoes", ["curta_id"])
    op.create_table(
        "comentarios",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conteudo", sa.Text(), nullable=False),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(), nullable=True),
        sa.Column("eliminado_em", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_comentarios_curta", "comentarios", ["curta_id"])
    op.create_index("idx_comentarios_utilizador", "comentarios", ["utilizador_id"])
    op.create_table(
        "favoritos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("adicionado_em", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("utilizador_id", "curta_id", name="favoritos_utilizador_id_curta_id_key"),
    )
    op.create_index("idx_favoritos_utilizador", "favoritos", ["utilizador_id"])
    op.create_table(
        "downloads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("curta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("curtas_metragens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path_local", sa.String(), nullable=True),
        sa.Column("descarregado_em", sa.DateTime(), nullable=False),
        sa.Column("eliminado_em", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_downloads_curta", "downloads", ["curta_id"])
    op.create_index("idx_downloads_utilizador", "downloads", ["utilizador_id"])
    op.create_table(
        "system_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tipo_evento", sa.String(100), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_logs_tipo_evento", "system_logs", ["tipo_evento"])
    op.create_index("idx_logs_utilizador", "system_logs", ["utilizador_id"])
    op.create_index("idx_logs_ip", "system_logs", ["ip_address"])


def downgrade() -> None:
    op.drop_table("system_logs")
    op.drop_table("downloads")
    op.drop_table("favoritos")
    op.drop_table("comentarios")
    op.drop_table("avaliacoes")
    op.drop_table("visualizacoes")
    op.drop_table("streaming_variantes")
    op.drop_table("media_assets")
    op.drop_table("curta_tags")
    op.drop_table("curtas_metragens")
    op.drop_table("recuperacao_password")
    op.drop_table("access_tokens")
    op.drop_table("users")
    op.drop_table("role_permissions")
    op.drop_table("tags")
    op.drop_table("roles")
    op.drop_table("permissions")
    op.drop_table("categorias")
