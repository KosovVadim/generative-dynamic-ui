FROM node:22-bookworm-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ENV BACKEND_ORIGIN=http://127.0.0.1:8001 NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim-bookworm
ARG FORMA_RELEASE=
ENV FORMA_RELEASE=${FORMA_RELEASE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production BACKEND_ORIGIN=http://127.0.0.1:8001 \
    DATABASE_URL=sqlite+aiosqlite:////app/data/forma.sqlite
COPY backend/requirements.txt ./
COPY alembic.ini ./
COPY backend ./backend
COPY ai_engine ./ai_engine
COPY rag ./rag
COPY tools ./tools
COPY mcp_server ./mcp_server
COPY shared ./shared
COPY data/docs ./data/docs
COPY --from=frontend-build /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-build --chown=10001:10001 /frontend /app/frontend
COPY scripts/start-railway.sh /app/start-railway.sh
RUN pip install --no-cache-dir -r requirements.txt && mkdir -p /app/data/index /app/sources && chown -R 10001 /app/data/index /app/sources /app/data
USER 10001
EXPOSE 8000
CMD ["bash", "/app/start-railway.sh"]
