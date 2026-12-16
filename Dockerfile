# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# git fetches the gtfs-zone-vocab git dependency.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra pipeline --no-install-project

COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra pipeline
RUN .venv/bin/pybabel compile -d src/gtfs_zone_timetable_sites/locales

# ---

# tippecanoe for the root globe's routes.pmtiles; not packaged in bookworm.
FROM debian:bookworm-slim AS tippecanoe

ARG TIPPECANOE_VERSION=2.53.0
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates curl libsqlite3-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL "https://github.com/felt/tippecanoe/archive/refs/tags/${TIPPECANOE_VERSION}.tar.gz" \
        | tar -xz -C /tmp \
    && make -C "/tmp/tippecanoe-${TIPPECANOE_VERSION}" -j"$(nproc)" tippecanoe \
    && install -m 0755 "/tmp/tippecanoe-${TIPPECANOE_VERSION}/tippecanoe" /usr/local/bin/

# ---

# The Astro frontend and its dependencies, which site_pages_astro builds over
# each shard's site data at run time.
FROM node:24-bookworm-slim AS web

# git fetches the gtfs-zone-web-common git dependency.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json web/
RUN corepack enable \
    && COREPACK_ENABLE_DOWNLOAD_PROMPT=0 pnpm install --frozen-lockfile --filter ./web
COPY schema/ ./schema/
COPY web/ ./web/

# ---

# Debian rather than alpine: Dagster's dependencies ship manylinux wheels only.
FROM python:3.13-slim-bookworm

WORKDIR /app

RUN groupadd -r flier && useradd -r -g flier flier

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY --from=tippecanoe /usr/local/bin/tippecanoe /usr/local/bin/tippecanoe
COPY sites.yaml pyproject.toml ./
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /app/node_modules /app/node_modules
COPY --from=web /app/schema /app/schema
# astro writes .astro/ and its Vite cache under web/ as it builds.
COPY --from=web --chown=flier:flier /app/web /app/web

# One OpenBLAS thread: per-core buffers would take about 1.2 GB of each
# worker's address-space cap on a 16-core node.
ENV PATH="/app/.venv/bin:$PATH" \
    DAGSTER_HOME=/app/dagster_home \
    TIMETABLE_SITES_CONFIG=/app/sites.yaml \
    TIMETABLE_SITES_WEB=/app/web \
    OPENBLAS_NUM_THREADS=1

# DAGSTER_HOME must exist and be writable by the runtime user.
RUN mkdir -p /app/dagster_home && chown flier:flier /app/dagster_home

USER flier

CMD ["dagster", "api", "grpc", "-h", "0.0.0.0", "-p", "4000", "-m", "gtfs_zone_timetable_sites.pipeline.definitions"]
