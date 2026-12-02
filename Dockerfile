FROM node:22.21.1-bookworm-slim AS frontend
WORKDIR /frontend
RUN npm install --global pnpm@10.23.0
COPY src/nextbench/web/frontend/package.json src/nextbench/web/frontend/pnpm-lock.yaml src/nextbench/web/frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY src/nextbench/web/frontend/ ./
RUN pnpm build

FROM python:3.12.12-slim-bookworm AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.12.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --no-dev --frozen

FROM python:3.12.12-slim-bookworm AS production
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid 1000 --create-home app \
    && mkdir /data && chown app:app /data
WORKDIR /app
COPY --from=dependencies --chown=app:app /app /app
COPY --from=frontend --chown=app:app /frontend/dist /app/src/nextbench/web/frontend/dist
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic
ENV PATH="/app/.venv/bin:$PATH" NEXTBENCH_ENVIRONMENT=production \
    NEXTBENCH_DATABASE_URL=sqlite+aiosqlite:////data/nextbench.db
USER app
EXPOSE 8000
# Run `alembic upgrade head` as an explicit operator step before accepting traffic.
CMD ["uvicorn", "nextbench.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
