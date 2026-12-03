"""Portfolio ownership and ordered content; identity is never an email address."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
)

from nextbench.db import metadata


def timestamps():
    return Column("created_at", BigInteger, nullable=False), Column(
        "updated_at", BigInteger, nullable=False
    )


users = Table(
    "users",
    metadata,
    Column("id", String, primary_key=True),
    Column("issuer", Text, nullable=False),
    Column("subject", Text, nullable=False),
    Column("email", Text),
    Column("display_name", Text),
    Column("disabled_at", BigInteger),
    *timestamps(),
    UniqueConstraint("issuer", "subject"),
    CheckConstraint("length(issuer)>0 AND length(subject)>0", name="identity"),
)
portfolios = Table(
    "portfolios",
    metadata,
    Column("id", String, primary_key=True),
    Column(
        "owner_user_id",
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    ),
    Column("time_zone", Text, nullable=False, server_default="America/New_York"),
    Column("revision", BigInteger, nullable=False, server_default="0"),
    # Public profile: opt-in, on the portfolio (never the Auth0 identity). The
    # handle is written once and never released; dtos/content.py owns its rules.
    Column("handle", Text, unique=True),
    Column("public_display_name", Text),
    Column("profile_public", Boolean, nullable=False, server_default=false()),
    *timestamps(),
    CheckConstraint("revision>=0", name="revision"),
    CheckConstraint(
        "handle IS NULL OR (length(handle) BETWEEN 3 AND 30 "
        "AND handle = lower(handle))",
        name="handle",
    ),
    CheckConstraint(
        "public_display_name IS NULL OR "
        "length(trim(public_display_name)) BETWEEN 1 AND 100",
        name="public_display_name",
    ),
    CheckConstraint(
        "profile_public = false OR handle IS NOT NULL", name="profile_handle"
    ),
)
STAGES = (
    "Improving",
    "Stable",
    "Pre-release",
    "Incubator",
    "On deck",
    "Considering",
    "Tooling",
)
projects = Table(
    "projects",
    metadata,
    Column("id", String, primary_key=True),
    Column(
        "portfolio_id", ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    ),
    Column("name", Text, nullable=False),
    Column("stage", Text, nullable=False),
    Column("summary", Text, nullable=False, server_default=""),
    Column("repository_url", Text),
    Column("direction", Text, nullable=False, server_default=""),
    Column("notes", Text, nullable=False, server_default=""),
    # How much of the project the public profile shows; notes never appear.
    Column("visibility", Text, nullable=False, server_default="private"),
    Column("position", Integer, nullable=False),
    *timestamps(),
    UniqueConstraint("portfolio_id", "id"),
    UniqueConstraint("portfolio_id", "position"),
    CheckConstraint("position>=0", name="position"),
    CheckConstraint("visibility IN ('private','summary','full')", name="visibility"),
    CheckConstraint(
        "stage IN ('Improving','Stable','Pre-release','Incubator',"
        "'On deck','Considering','Tooling')",
        name="stage",
    ),
    CheckConstraint("length(trim(name)) BETWEEN 1 AND 200", name="name"),
    CheckConstraint(
        "length(summary)<=4000 AND length(direction)<=50000 AND length(notes)<=50000",
        name="text_limits",
    ),
    CheckConstraint(
        "repository_url IS NULL OR length(repository_url)<=2048", name="url_length"
    ),
)
next_steps = Table(
    "next_steps",
    metadata,
    Column("id", String, primary_key=True),
    Column("portfolio_id", String, nullable=False),
    Column("project_id", String, nullable=False),
    Column("text", Text, nullable=False),
    Column("due_on", Text),
    Column("completed_at", BigInteger),
    Column("position", Integer, nullable=False),
    *timestamps(),
    ForeignKeyConstraint(
        ["portfolio_id", "project_id"],
        ["projects.portfolio_id", "projects.id"],
        ondelete="CASCADE",
    ),
    UniqueConstraint("project_id", "position"),
    CheckConstraint("position>=0", name="position"),
    CheckConstraint("length(trim(text)) BETWEEN 1 AND 500", name="text"),
)
weekly_goals = Table(
    "weekly_goals",
    metadata,
    Column("id", String, primary_key=True),
    Column(
        "portfolio_id", ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    ),
    Column("project_id", String),
    Column("week_start_on", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("completed_at", BigInteger),
    Column("position", Integer, nullable=False),
    *timestamps(),
    ForeignKeyConstraint(
        ["portfolio_id", "project_id"], ["projects.portfolio_id", "projects.id"]
    ),
    UniqueConstraint("portfolio_id", "week_start_on", "position"),
    CheckConstraint("position>=0", name="position"),
    CheckConstraint("length(trim(text)) BETWEEN 1 AND 500", name="text"),
)
Index("ix_weekly_goals_project", weekly_goals.c.portfolio_id, weekly_goals.c.project_id)
