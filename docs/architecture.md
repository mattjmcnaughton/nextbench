# Architecture and operations

## Boundaries

Composed from `mattjmcnaughton/templates` `python-web` and `frontend-react` at
`72a28b9` (recorded research checkout). HTTP routers and the real MCP SDK adapter
call the same content controllers/services/repositories. Pydantic command DTOs are
separate from SQLAlchemy Core tables. React uses TanStack Query and Router.

`models/portfolio.py` owns users, portfolios, projects, next steps and weekly
goals. `models/auth.py` owns browser sessions, login transactions, API keys,
OAuth clients/requests/codes/connections/refresh-token history. The initial
Alembic migration is tracked. No normal app request creates the schema.

## Ownership, dates, order and concurrency

Identity is unique issuer + subject, never email. Auth0 verifies identity;
verified-email allowlisting separately grants admission. Anyone signed out may
leave an email on the homepage (`access_requests`); it is outside every
portfolio, is listed only by the operator CLI and never admits anyone. Each user owns one
portfolio; all content queries and foreign-key relations enforce that boundary.
Shared portfolios and membership are deferred, not silently modeled as personas.
A portfolio's opt-in public profile (handle, display name, switch) lives on the
portfolio, not the identity. `services/profile.py` serves it with its own
queries that check handle, switch and project visibility together; it never
reuses the owner snapshot.

Project positions describe one full-list order. Search/filter never renumbers it.
Drag inserts before the target's full-list anchor; arrow controls swap full-list
neighbors. Next steps and each Monday's goals have their own dense order.
Deleting a project deletes its steps and unlinks, but preserves, weekly goals.
Carry-forward copies selected unfinished goals to a later Monday, preserving the
originals. ISO dates are calendar values; completion/audit times are epoch
milliseconds. The portfolio IANA timezone (initially America/New_York) determines
the current week, not the browser/server timezone.

All mutations take an expected portfolio revision. `write_transaction` serializes
writes (`BEGIN IMMEDIATE` on SQLite, an advisory lock on Postgres); revision comparison and increment happen inside the transaction.
HTTP missing If-Match is 428, stale is 412. No silent retry or draft reset.
Import validates the entire bounded document, presents a digest/summary/revision,
and atomically replaces content only on explicit confirmation. It generates fresh
IDs and remaps links, never imports identities or credentials. All mutations
enforce the 10 MiB content budget, not only imports.

## Authentication and authorization

Opaque browser sessions are HttpOnly/SameSite cookies; only their SHA-256 digests
are persisted. Auth0 OIDC uses state, nonce, PKCE and verified ID-token claims.
Unsafe browser requests require exact Origin and session-bound CSRF. Browser-only
settings manage keys/connections. API keys are random, hashed and displayed once;
they inherit no administrative powers. Explicit Authorization headers are
authoritative: invalid bearer credentials never fall back to a valid cookie.

Nextbench issues its own MCP-only OAuth credentials; Auth0 browser sign-in is not
the MCP authorization server. Public clients use S256 PKCE, persisted single-use
codes, exact resource/client/redirect binding, anti-framing consent, and rotating
refresh tokens. Replaying any spent code/refresh token revokes its whole family.
Access lifetime is 1 hour, refresh idle lifetime 30 days, absolute family lifetime
90 days. CIMD fetching pins public DNS/IP results, preserves TLS hostname
validation, forbids proxies/redirects/compression, and limits time/body size.
Limited immutable DCR supports public clients only (registry capped at 1,000).

API keys authorize REST and MCP; OAuth access tokens authorize MCP only. Both use
the same per-operation scopes. Reads require read; writes require write; delete
requires write + delete; import requires read + write + delete + import. A
write-only credential receives only revision metadata, not private snapshots.

## Database operation

Production runs on Postgres (Neon) through asyncpg; SQLite (aiosqlite) remains the
local default. Both use the same `NEXTBENCH_DATABASE_URL` for the app and Alembic.
Every write runs inside `db.write_transaction`, which admits one writer at a time:
`BEGIN IMMEDIATE` on SQLite, a transaction-scoped `pg_advisory_xact_lock` on
Postgres. Revision compare-and-increment, single-use codes, refresh rotation and
first-login provisioning rely on that serialization rather than row locks. Reads
that need one snapshot use `read_transaction` (REPEATABLE READ on Postgres).
SQLite connections enable foreign keys, WAL, synchronous FULL and a 5-second busy
timeout. Because Neon closes idle connections, a pooled connection idle for
10 seconds or more is pinged and replaced if dead before use; one returned more
recently is reused without the three-round-trip ping.

Run one app worker. Migrate explicitly before traffic with the migration-owner
credential, never from the running app. In-memory abuse limits are bounded and
reset on restart; the trusted socket IP, not arbitrary X-Forwarded-For, is used. A
reverse proxy needs its own limits before scaling beyond this model. Consent
approvals additionally have a persisted per-user hourly cap.

### Database roles

`nextbench_owner` owns database `nextbench` and runs migrations from an orb; it
never reaches the runtime. `nextbench_app` is the runtime login: no superuser,
create-role, create-db or bypass-RLS rights, no role memberships, and no `CREATE`
on `public`. Create it with SQL as the owner (a console-created Neon role joins
`neon_superuser`), and set default privileges so tables created by later
migrations are usable without a manual grant:

```sql
CREATE ROLE nextbench_app LOGIN PASSWORD '...' NOINHERIT;
REVOKE ALL ON DATABASE nextbench FROM PUBLIC;
GRANT CONNECT ON DATABASE nextbench TO nextbench_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO nextbench_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nextbench_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nextbench_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nextbench_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO nextbench_app;
```

The app needs only those rights: `/readyz` reads `alembic_version`, and
`pg_advisory_xact_lock` is available to every role. Run migrations with
`NEXTBENCH_ENVIRONMENT` unset, so they need no Auth0 configuration:

```sh
PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt \
NEXTBENCH_DATABASE_URL="<owner postgresql+asyncpg URL with ?ssl=verify-full>" \
uv run alembic upgrade head
```

The initial migration was edited for Postgres before its first deployment. A local
SQLite database created from an earlier checkout no longer matches it; delete it and
run `alembic upgrade head` again.

### Restore

Operational backups are the provider's restore history (Neon point-in-time
restore). Content JSON export is not a disaster-recovery backup. A Neon restore
happens in place and the app reconnects, so stop the app first, restore, then remove
every session, API key and OAuth grant before starting it again, so an older
recovery point cannot resurrect revoked credentials:

```sh
uv run python -m nextbench.operations invalidate-credentials --yes
uv run python -m nextbench.operations cleanup
```

Both use `NEXTBENCH_DATABASE_URL` and print the target host and database.
Invalidation refuses to run without `--yes`. Users then sign in again and recreate
API keys and MCP connections. Cleanup retains spent-code/refresh digests for the
entire live family so expiration cannot erase replay detection. No cron
schedule is provisioned automatically.

## Validation boundaries

Automated integration and transport checks exercise a real database (SQLite by
default, Postgres when `NEXTBENCH_TEST_DATABASE_URL` is set, as in CI),
Auth0 protocol doubles, OAuth lifecycle/replay, scopes, owner isolation, concurrent
revisions and rollback. They are not a live Auth0 tenant login or a Codex/Claude
interoperability certification. Before deployment, verify real HTTPS callbacks,
external clients, reverse-proxy limits, a Neon restore drill,
and the proposed single-worker operational model with the owner.
