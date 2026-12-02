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
verified-email allowlisting separately grants admission. Each user owns one
portfolio; all content queries and foreign-key relations enforce that boundary.
Shared portfolios and membership are deferred, not silently modeled as personas.

Project positions describe one full-list order. Search/filter never renumbers it.
Drag inserts before the target's full-list anchor; arrow controls swap full-list
neighbors. Next steps and each Monday's goals have their own dense order.
Deleting a project deletes its steps and unlinks, but preserves, weekly goals.
Carry-forward copies selected unfinished goals to a later Monday, preserving the
originals. ISO dates are calendar values; completion/audit times are epoch
milliseconds. The portfolio IANA timezone (initially America/New_York) determines
the current week, not the browser/server timezone.

All mutations take an expected portfolio revision. `BEGIN IMMEDIATE` serializes
SQLite writes; revision comparison and increment happen inside the transaction.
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

## SQLite operation

Run one app worker on one host with a durable local filesystem, not NFS. Every
application connection enables foreign keys, WAL, synchronous FULL and a 5-second
busy timeout. Migrate explicitly before traffic. In-memory abuse limits are
bounded and reset on restart; the trusted socket IP, not arbitrary X-Forwarded-For,
is used. A reverse proxy needs its own limits before scaling beyond this model.
Consent approvals additionally have a persisted per-user hourly cap.

Use SQLite's online backup API, not a copy of only the main file while WAL is live:

```sh
uv run python -m nextbench.operations backup nextbench.db backup-2026-12-01.db
uv run python -m nextbench.operations restore backup-2026-12-01.db isolated-restore.db
uv run python -m nextbench.operations cleanup nextbench.db
```

Copies refuse overwrite, use mode 0600, and pass integrity/foreign-key checks.
Treat backups as sensitive: encrypt before off-host storage and never serve them.
Restore into an isolated path while offline, then switch the configured database
only after verification. Restore removes all sessions, keys and OAuth grants so
old revoked credentials cannot resurrect. Content JSON export is not a database
disaster-recovery backup. Cleanup retains spent-code/refresh digests for the
entire live family so expiration cannot erase replay detection. No cron schedule
or retention storage is provisioned automatically.

## Validation boundaries

Automated integration and transport checks exercise real file-backed SQLite,
Auth0 protocol doubles, OAuth lifecycle/replay, scopes, owner isolation, concurrent
revisions and rollback. They are not a live Auth0 tenant login or a Codex/Claude
interoperability certification. Before deployment, verify real HTTPS callbacks,
external clients, reverse-proxy limits, encrypted off-host backups/restore drill,
and the proposed single-host operational model with the owner.
