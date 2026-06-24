"""add live_streams table for live streaming (RF24)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-06-23 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "live_streams",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("criador_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="ativa"),
        sa.Column("rtmp_url", sa.String(500), nullable=False),
        sa.Column("hls_url", sa.String(500), nullable=False),
        sa.Column("iniciado_em", sa.DateTime(), nullable=False),
        sa.Column("terminado_em", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_live_status", "live_streams", ["status"])
    op.create_index("idx_live_criador", "live_streams", ["criador_id"])


def downgrade() -> None:
    op.drop_index("idx_live_criador", table_name="live_streams")
    op.drop_index("idx_live_status", table_name="live_streams")
    op.drop_table("live_streams")
