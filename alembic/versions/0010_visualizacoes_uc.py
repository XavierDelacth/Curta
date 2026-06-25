"""add unique constraint on (utilizador_id, curta_id) to visualizacoes

Revision ID: 0010_visualizacoes_uc
Revises: 0009_add_segundos_assistidos
Create Date: 2026-06-25

"""
from typing import Sequence, Union

from alembic import op


revision: str = "0010_visualizacoes_uc"
down_revision: Union[str, Sequence[str], None] = "0009_add_segundos_assistidos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "visualizacoes_utilizador_id_curta_id_key",
        "visualizacoes",
        ["utilizador_id", "curta_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "visualizacoes_utilizador_id_curta_id_key",
        "visualizacoes",
    )
