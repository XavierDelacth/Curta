"""add index on titulo for ilike search

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-06-20 19:30:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("idx_curtas_titulo", "curtas_metragens", ["titulo"])


def downgrade() -> None:
    op.drop_index("idx_curtas_titulo", table_name="curtas_metragens")
