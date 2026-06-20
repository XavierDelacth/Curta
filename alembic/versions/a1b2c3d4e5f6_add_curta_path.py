"""add curta_path column to curtas_metragens

Revision ID: a1b2c3d4e5f6
Revises: 7a3e5b91c2d8
Create Date: 2026-06-20 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "7a3e5b91c2d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("curtas_metragens", sa.Column("curta_path", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("curtas_metragens", "curta_path")
