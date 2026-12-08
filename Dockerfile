FROM python:3.12-slim

# Public, non-secret Polar.sh settings are baked in as defaults so that a host
# with a single-secret limit (e.g. MCPize free plan) only has to store
# DATA_GO_KR_API_KEY. Any host can still override each value with its own env.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    MCP_TRANSPORT=http \
    PORT=8000 \
    POLAR_ORGANIZATION_ID=27647f2b-ce01-49c8-b22c-faf1d0865840 \
    POLAR_BENEFIT_ID=017169a8-1c69-40c5-88f1-a8eb3d1c5785 \
    POLAR_CHECKOUT_URL=https://buy.polar.sh/polar_cl_8bUztRZ4qehVnn4MhW7NiFTNXdsD9C7btllrn1ADUpc

WORKDIR /app

RUN useradd --create-home --shell /bin/bash mcp

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=mcp:mcp . ./

USER mcp

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, socket; socket.create_connection(('127.0.0.1', int(os.environ.get('PORT') or 8000)), 3)" || exit 1

CMD ["python", "-m", "korea_data_mcp"]
