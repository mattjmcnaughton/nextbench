"""Persisted authentication state; secret credentials are stored only as digests."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from nextbench.db import metadata
from nextbench.models.portfolio import timestamps


def identity_columns():
    return (
        Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        Column(
            "portfolio_id",
            ForeignKey("portfolios.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )


browser_sessions = Table(
    "browser_sessions",
    metadata,
    Column("id", String, primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_digest", String, unique=True, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("revoked_at", BigInteger),
)
login_transactions = Table(
    "login_transactions",
    metadata,
    Column("id", String, primary_key=True),
    Column("state_digest", String, unique=True, nullable=False),
    Column("binding_digest", String, unique=True, nullable=False),
    Column("nonce", String, nullable=False),
    Column("pkce_verifier", String, nullable=False),
    Column("return_path", Text, nullable=False, server_default="/"),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
)
api_keys = Table(
    "api_keys",
    metadata,
    Column("id", String, primary_key=True),
    *identity_columns(),
    Column("name", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("token_digest", String, unique=True, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger),
    Column("revoked_at", BigInteger),
)
oauth_clients = Table(
    "oauth_clients",
    metadata,
    Column("id", String, primary_key=True),
    Column("client_name", Text, nullable=False),
    Column("redirect_uris", Text, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("revoked_at", BigInteger),
)
oauth_requests = Table(
    "oauth_requests",
    metadata,
    Column("id", String, primary_key=True),
    Column(
        "session_id",
        ForeignKey("browser_sessions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "portfolio_id", ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    ),
    Column("client_id", Text, nullable=False),
    Column("client_name", Text, nullable=False),
    Column("redirect_uri", Text, nullable=False),
    Column("state", Text),
    Column("resource", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("code_challenge", Text, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("consumed_at", BigInteger),
)
oauth_connections = Table(
    "oauth_connections",
    metadata,
    Column("id", String, primary_key=True),
    *identity_columns(),
    Column("client_id", Text, nullable=False),
    Column("client_name", Text, nullable=False),
    Column("resource", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("access_digest", String, unique=True, nullable=False),
    Column("access_expires_at", BigInteger, nullable=False),
    Column("refresh_expires_at", BigInteger),
    Column("absolute_expires_at", BigInteger, nullable=False),
    *timestamps(),
    Column("revoked_at", BigInteger),
    UniqueConstraint("user_id", "portfolio_id", "id"),
)
oauth_codes = Table(
    "oauth_codes",
    metadata,
    Column("id", String, primary_key=True),
    *identity_columns(),
    Column("client_id", Text, nullable=False),
    Column("client_name", Text, nullable=False),
    Column("redirect_uri", Text, nullable=False),
    Column("resource", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("code_digest", String, unique=True, nullable=False),
    Column("code_challenge", Text, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("used_at", BigInteger),
    Column("connection_id", String),
    ForeignKeyConstraint(
        ["user_id", "portfolio_id", "connection_id"],
        [
            "oauth_connections.user_id",
            "oauth_connections.portfolio_id",
            "oauth_connections.id",
        ],
    ),
)
oauth_refresh_tokens = Table(
    "oauth_refresh_tokens",
    metadata,
    Column("id", String, primary_key=True),
    Column(
        "connection_id",
        ForeignKey("oauth_connections.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("token_digest", String, unique=True, nullable=False),
    Column("issued_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("used_at", BigInteger),
)
Index(
    "ix_refresh_current",
    oauth_refresh_tokens.c.connection_id,
    unique=True,
    sqlite_where=oauth_refresh_tokens.c.used_at.is_(None),
    postgresql_where=oauth_refresh_tokens.c.used_at.is_(None),
)
for table in (browser_sessions, api_keys, oauth_connections, oauth_codes):
    Index(f"ix_{table.name}_user_created", table.c.user_id, table.c.created_at)
for table in (
    browser_sessions,
    login_transactions,
    oauth_requests,
    oauth_codes,
    oauth_refresh_tokens,
):
    Index(f"ix_{table.name}_expiry", table.c.expires_at)
Index(
    "ix_browser_sessions_user_expiry",
    browser_sessions.c.user_id,
    browser_sessions.c.expires_at,
)
Index("ix_connections_absolute_expiry", oauth_connections.c.absolute_expires_at)
for table in (
    browser_sessions,
    login_transactions,
    api_keys,
    oauth_requests,
    oauth_codes,
):
    table.append_constraint(
        CheckConstraint(
            "expires_at IS NULL OR expires_at > created_at", name="expiry_order"
        )
    )
for table in (api_keys, oauth_requests, oauth_connections, oauth_codes):
    table.append_constraint(
        CheckConstraint("length(trim(scope)) BETWEEN 1 AND 256", name="scope_length")
    )
for table in (browser_sessions, api_keys, oauth_clients, oauth_connections):
    table.append_constraint(
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at", name="revocation_order"
        )
    )
oauth_connections.append_constraint(
    CheckConstraint(
        "updated_at >= created_at AND access_expires_at > created_at "
        "AND absolute_expires_at > created_at "
        "AND access_expires_at <= absolute_expires_at "
        "AND (refresh_expires_at IS NULL OR (refresh_expires_at > created_at "
        "AND refresh_expires_at <= absolute_expires_at))",
        name="lifetime_order",
    )
)
oauth_refresh_tokens.append_constraint(
    CheckConstraint(
        "expires_at > issued_at AND (used_at IS NULL OR used_at >= issued_at)",
        name="lifetime_order",
    )
)
oauth_codes.append_constraint(
    CheckConstraint(
        "(used_at IS NULL AND connection_id IS NULL) OR "
        "(used_at IS NOT NULL AND used_at >= created_at AND connection_id IS NOT NULL)",
        name="redemption_link",
    )
)
oauth_requests.append_constraint(
    CheckConstraint(
        "consumed_at IS NULL OR consumed_at >= created_at", name="consumption_order"
    )
)
api_keys.append_constraint(
    CheckConstraint("length(trim(name)) BETWEEN 1 AND 120", name="name_length")
)
REDIRECT_URIS_SHAPE = {
    "sqlite": "length(client_name) BETWEEN 1 AND 80 AND length(redirect_uris) <= 22000 "
    "AND json_valid(redirect_uris) AND json_type(redirect_uris) = 'array' "
    "AND json_array_length(redirect_uris) BETWEEN 1 AND 10",
    # CASE orders evaluation, so invalid JSON fails the check instead of the cast.
    "postgresql": "length(client_name) BETWEEN 1 AND 80 "
    "AND length(redirect_uris) <= 22000 AND CASE WHEN redirect_uris IS JSON ARRAY "
    "THEN json_array_length(redirect_uris::json) BETWEEN 1 AND 10 ELSE false END",
}
for dialect, condition in REDIRECT_URIS_SHAPE.items():
    oauth_clients.append_constraint(
        CheckConstraint(condition, name="metadata_shape").ddl_if(dialect=dialect)
    )

# Emails left on the signed-out homepage. Not users and outside every portfolio:
# admission is still the configured allowlist. The operator reads them with
# `python -m nextbench.access_requests`.
access_requests = Table(
    "access_requests",
    metadata,
    Column("id", String, primary_key=True),
    # Lowercased by the API; one row per address.
    Column("email", String(320), unique=True, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Index("ix_access_requests_created", "created_at"),
)
