"""Public profiles: portfolio handle/name/switch and per-project visibility

Revision ID: 7b2e4d1c9a35
Revises: 3f1a7c2d9b10
"""

import sqlalchemy as sa

from alembic import op

revision = "7b2e4d1c9a35"
down_revision = "3f1a7c2d9b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.add_column(sa.Column("handle", sa.Text(), nullable=True))
        batch.add_column(sa.Column("public_display_name", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column(
                "profile_public",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
        batch.create_unique_constraint(op.f("uq_portfolios_handle"), ["handle"])
        batch.create_check_constraint(
            op.f("ck_portfolios_handle"),
            "handle IS NULL OR (length(handle) BETWEEN 3 AND 30 "
            "AND handle = lower(handle))",
        )
        batch.create_check_constraint(
            op.f("ck_portfolios_public_display_name"),
            "public_display_name IS NULL OR "
            "length(trim(public_display_name)) BETWEEN 1 AND 100",
        )
        batch.create_check_constraint(
            op.f("ck_portfolios_profile_handle"),
            "profile_public = false OR handle IS NOT NULL",
        )
    with op.batch_alter_table("projects") as batch:
        batch.add_column(
            sa.Column("visibility", sa.Text(), server_default="private", nullable=False)
        )
        batch.create_check_constraint(
            op.f("ck_projects_visibility"),
            "visibility IN ('private','summary','full')",
        )


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_visibility"), type_="check")
        batch.drop_column("visibility")
    with op.batch_alter_table("portfolios") as batch:
        batch.drop_constraint(op.f("ck_portfolios_profile_handle"), type_="check")
        batch.drop_constraint(op.f("ck_portfolios_public_display_name"), type_="check")
        batch.drop_constraint(op.f("ck_portfolios_handle"), type_="check")
        batch.drop_constraint(op.f("uq_portfolios_handle"), type_="unique")
        batch.drop_column("profile_public")
        batch.drop_column("public_display_name")
        batch.drop_column("handle")
