"""add user_certificates table

Revision ID: 0007_add_user_certificates
Revises: e5f6a7b8c9d0
Create Date: 2026-06-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import uuid

revision: str = "0007_add_user_certificates"
down_revision: Union[str, Sequence[str], None] = ["e5f6a7b8c9d0", "d4e5f6a7b8c9"]
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_certificates",
        sa.Column("id", sa.UUID(), nullable=False, default=uuid.uuid4),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("serial_number", sa.String(64), nullable=False, unique=True),
        sa.Column("common_name", sa.String(255), nullable=False),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cert_pem", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_user_certificates_user_id", "user_certificates", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_certificates_user_id", table_name="user_certificates")
    op.drop_table("user_certificates")
