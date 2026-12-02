# Nextbench

- Run `.agents/setup` for pinned toolchains and frozen dependencies; use a login shell or prepend `$HOME/.local/share/nextbench-tools/node_modules/.bin` to PATH in non-login shells.
- `just gate-expensive` runs formatting, lint, types, frontend tests and backend unit/integration/ASGI transport tests. `pnpm --dir src/nextbench/web/frontend build` builds the actual UI. No live external-service test is included.
- Read `docs/architecture.md` before changing ownership, ordering, concurrency or authentication; `docs/api.md` describes the public HTTP/MCP contract and `docs/development.md` describes configuration and operation.
- HTTP and MCP must reuse the same validated content operations and authorization. Never introduce arbitrary SQL access or let bearer credentials inherit browser-only credential-management powers.
- Identity is issuer + subject, never email. Every content operation is portfolio-scoped. Preserve the distinction between Auth0 sign-in and application admission.
- Preserve the full-list project order across filtering. Writes compare a portfolio revision in the same transaction; conflicts retain drafts and require explicit review, never silent retry.
- Treat date-only values as calendar dates in the portfolio timezone. Carry-forward copies unfinished goals and preserves originals; deleting projects preserves and unlinks weekly goals.
- Use Alembic for schema changes. Normal startup/onboarding must not seed data or create tables. `python -m nextbench.demo` is an explicit local/test synthetic fixture only.
- Frontend lives in `src/nextbench/web/frontend`; generate routes before TypeScript. Generated route/build files are not source edits. Review dependency scripts and preserve seven-day minimum release age in both package managers.
- Keep scratch and validation harnesses under `.amp/in/orb-backup/`; do not package demo databases, credentials or orb artifacts. For browser checks use supervised orb services, not shell background servers.
