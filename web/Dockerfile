# syntax=docker/dockerfile:1
# The UI code location (web/): Dagster (pipeline/) over the render step's
# runner (render/) and the frontend build, rendering pages in process with
# Node. Build from the repo root:
#   docker build -f web/Dockerfile .
FROM node:26-bookworm-slim AS web

WORKDIR /app

RUN corepack enable

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY web/package.json ./web/
RUN --mount=type=cache,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile --filter gtfs-zone-timetable-sites-web

COPY schema/ ./schema/
COPY web/ ./web/
RUN pnpm --filter gtfs-zone-timetable-sites-web run build

# ---

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS pipeline

# The venv's scripts name their interpreter by path: built where it runs.
WORKDIR /app/web/pipeline

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY web/pipeline/pyproject.toml web/pipeline/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY web/pipeline/src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ---

# Debian rather than alpine: Dagster's dependencies ship manylinux wheels only.
FROM python:3.13-slim-bookworm

WORKDIR /app

RUN groupadd -r pages && useradd -r -g pages pages

COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=pipeline /app/web/pipeline/.venv /app/web/pipeline/.venv
COPY --from=web /app/web/dist /app/web/dist
COPY --from=web /app/web/render /app/web/render

ENV PATH="/app/web/pipeline/.venv/bin:$PATH" \
    DAGSTER_HOME=/app/dagster_home \
    PAGES_WEB_DIR=/app/web \
    NODE_ENV=production

# DAGSTER_HOME must exist and be writable by the runtime user.
RUN mkdir -p /app/dagster_home && chown pages:pages /app/dagster_home

USER pages

CMD ["dagster", "api", "grpc", "-h", "0.0.0.0", "-p", "4000", "-m", "gtfs_zone_timetable_sites_pages.definitions"]
