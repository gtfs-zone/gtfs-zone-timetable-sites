# syntax=docker/dockerfile:1
# The page server (web/). Build from the repo root:
#   docker build -f web/Dockerfile .
FROM node:24-slim AS builder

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

FROM node:24-slim

WORKDIR /app

COPY --from=builder /app/web/dist ./dist

# PAGE_CACHE_DIR's usual place: the server runs as node and writes its pages there.
RUN mkdir /app/page-cache && chown node:node /app/page-cache

ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=4321

USER node

EXPOSE 4321

CMD ["node", "dist/server/entry.mjs"]
