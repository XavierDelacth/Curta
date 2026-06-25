"""add content_hash and certificate_serial to curtas_metragens

Revision ID: 0011_curtas_content_hash
Revises: 0010_visualizacoes_uc
Create Date: 2026-06-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0011_curtas_content_hash"
down_revision: Union[str, Sequence[str], None] = "0010_visualizacoes_uc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("curtas_metragens", sa.Column("content_hash", sa.String(64), nullable=True))
    op.add_column("curtas_metragens", sa.Column("certificate_serial", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("curtas_metragens", "certificate_serial")
    op.drop_column("curtas_metragens", "content_hash")
