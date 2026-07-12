"""add qualidade_ssim to media_assets

Revision ID: 0013_add_qualidade_ssim
Revises: 0012_solicitacoes_permissao
Create Date: 2026-07-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0013_add_qualidade_ssim"
down_revision: Union[str, Sequence[str], None] = "0012_solicitacoes_permissao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "media_assets",
        sa.Column("qualidade_ssim", sa.Numeric(6, 6), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("media_assets", "qualidade_ssim")
