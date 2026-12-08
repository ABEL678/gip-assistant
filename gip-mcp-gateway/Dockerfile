# gip-mcp-gateway — образ MCP-шлюза агентов (шаг 4.3).
# Build context — корень репозитория:
#   docker build -f gip-mcp-gateway/Dockerfile -t gip-mcp-gateway .
# В образ НЕ попадают SQLAlchemy/asyncpg/psycopg2: шлюз ходит только в HTTP API backend.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Непривилегированный пользователь 10001 (совпадает с `user:` в compose).
RUN groupadd --system --gid 10001 gateway \
    && useradd --system --uid 10001 --gid 10001 \
       --no-create-home --shell /usr/sbin/nologin gateway

COPY gip-mcp-gateway/ /app/gip-mcp-gateway/
RUN pip install --no-cache-dir /app/gip-mcp-gateway

USER 10001:10001
EXPOSE 8080

# /healthz не требует auth; healthcheck без внешних утилит (только stdlib).
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2); sys.exit(0 if r.status == 200 else 1)"]

CMD ["uvicorn", "gip_mcp_gateway.app:app", "--host", "0.0.0.0", "--port", "8080"]
