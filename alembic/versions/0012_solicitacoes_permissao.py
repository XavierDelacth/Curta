"""add solicitacoes_permissao table

Revision ID: 0012_solicitacoes_permissao
Revises: 0011_curtas_content_hash
Create Date: 2026-06-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0012_solicitacoes_permissao"
down_revision: Union[str, Sequence[str], None] = "0011_curtas_content_hash"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "solicitacoes_permissao",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("utilizador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="pendente"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("respondido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("respondido_por", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("motivo_rejeicao", sa.Text, nullable=True),
        sa.CheckConstraint("estado IN ('pendente', 'aceite', 'rejeitado')", name="chk_estado"),
        sa.UniqueConstraint("utilizador_id", "estado", name="uq_utilizador_pendente"),
    )
    op.create_index("idx_solicitacoes_estado", "solicitacoes_permissao", ["estado"])
    op.create_index("idx_solicitacoes_utilizador", "solicitacoes_permissao", ["utilizador_id"])


def downgrade() -> None:
    op.drop_table("solicitacoes_permissao")
