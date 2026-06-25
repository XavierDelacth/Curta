"""add ultimo_chunk_em to live_streams for auto-termination

Revision ID: e5f6a7b8c9d0
Revises: 717e3cae0857
Create Date: 2026-06-24 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "717e3cae0857"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("live_streams", sa.Column("ultimo_chunk_em", sa.DateTime(), nullable=True))
    op.create_index("idx_live_ultimo_chunk", "live_streams", ["ultimo_chunk_em"])


def downgrade() -> None:
    op.drop_index("idx_live_ultimo_chunk", table_name="live_streams")
    op.drop_column("live_streams", "ultimo_chunk_em")
