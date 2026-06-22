"""add_erro_and_a_processar_to_status_check

Revision ID: 717e3cae0857
Revises: c3d4e5f6a7b8
Create Date: 2026-06-22 09:55:47.716596

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '717e3cae0857'
down_revision: Union[str, None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('curtas_metragens_status_check', 'curtas_metragens', type_='check')
    op.create_check_constraint(
        'curtas_metragens_status_check',
        'curtas_metragens',
        sa.text("status = ANY (ARRAY['rascunho'::character varying, 'a_processar'::character varying, 'publicado'::character varying, 'erro'::character varying, 'removido'::character varying])"),
    )


def downgrade() -> None:
    op.drop_constraint('curtas_metragens_status_check', 'curtas_metragens', type_='check')
    op.create_check_constraint(
        'curtas_metragens_status_check',
        'curtas_metragens',
        sa.text("status = ANY (ARRAY['rascunho'::character varying, 'publicado'::character varying, 'removido'::character varying])"),
    )
