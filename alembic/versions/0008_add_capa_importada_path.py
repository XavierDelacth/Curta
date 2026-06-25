"""add capa_importada_path column to curtas_metragens

Revision ID: 0008_add_capa_importada_path
Revises: 0007_add_user_certificates
Create Date: 2026-06-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_add_capa_importada_path"
down_revision: Union[str, Sequence[str], None] = "0007_add_user_certificates"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("curtas_metragens", sa.Column("capa_importada_path", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("curtas_metragens", "capa_importada_path")
