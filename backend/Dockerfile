FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini .
COPY backend ./backend
COPY ai_engine ./ai_engine
COPY rag ./rag
COPY tools ./tools
COPY mcp_server ./mcp_server
COPY shared ./shared
COPY data/docs ./data/docs
RUN mkdir -p /app/data/index /app/sources && chown -R 10001 /app/data/index /app/sources
USER 10001
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --no-access-log"]
