"""merge_heads

Revision ID: 0425cc875d33
Revises: 0013_add_qualidade_ssim, f6a7b8c9d0e1
Create Date: 2026-07-14 20:40:40.595571

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0425cc875d33'
down_revision: Union[str, None] = ('0013_add_qualidade_ssim', 'f6a7b8c9d0e1')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
