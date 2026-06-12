"""tornar atualizado_em nulo nas 4 tabelas que estavam NOT NULL

Revision ID: 7a3e5b91c2d8
Revises: 922833646689
Create Date: 2026-06-10 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7a3e5b91c2d8"
down_revision: Union[str, None] = "922833646689"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("users", "atualizado_em", nullable=True)
    op.alter_column("curtas_metragens", "atualizado_em", nullable=True)
    op.alter_column("avaliacoes", "atualizado_em", nullable=True)
    op.alter_column("comentarios", "atualizado_em", nullable=True)


def downgrade() -> None:
    op.alter_column("comentarios", "atualizado_em", nullable=False)
    op.alter_column("avaliacoes", "atualizado_em", nullable=False)
    op.alter_column("curtas_metragens", "atualizado_em", nullable=False)
    op.alter_column("users", "atualizado_em", nullable=False)
