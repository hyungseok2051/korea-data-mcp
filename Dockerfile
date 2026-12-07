FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    MCP_TRANSPORT=http \
    PORT=8000

WORKDIR /app

RUN useradd --create-home --shell /bin/bash mcp

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=mcp:mcp . .

USER mcp

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8000), 3)" || exit 1

CMD ["python", "-m", "korea_data_mcp"]
