"""Access requests left on the signed-out homepage

Revision ID: 3f1a7c2d9b10
Revises: c8554913e720
"""

import sqlalchemy as sa

from alembic import op

revision = "3f1a7c2d9b10"
down_revision = "c8554913e720"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "access_requests",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_requests")),
        sa.UniqueConstraint("email", name=op.f("uq_access_requests_email")),
    )
    op.create_index(
        "ix_access_requests_created", "access_requests", ["created_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_access_requests_created", table_name="access_requests")
    op.drop_table("access_requests")
