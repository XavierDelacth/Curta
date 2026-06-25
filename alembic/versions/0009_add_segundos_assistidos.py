"""add segundos_assistidos column to visualizacoes

Revision ID: 0009_add_segundos_assistidos
Revises: 0008_add_capa_importada_path
Create Date: 2026-06-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_add_segundos_assistidos"
down_revision: Union[str, Sequence[str], None] = "0008_add_capa_importada_path"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("visualizacoes", sa.Column("segundos_assistidos", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("visualizacoes", "segundos_assistidos")
