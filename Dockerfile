# Use the bundled Dockerfile frontend to avoid a separate Docker Hub pull.
ARG PYTHON_REGISTRY=docker.io/library
FROM ${PYTHON_REGISTRY}/python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends restic ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./

RUN uv sync --no-cache --locked --extra telegram --extra ai --no-install-project

COPY src ./src
COPY data ./data
COPY scripts/railway_start.py /app/railway_start.py

RUN uv sync --no-cache --locked --extra telegram --extra ai

RUN useradd --create-home appuser \
    && mkdir -p /app/.splitlab \
    && chown -R appuser:appuser /app/.splitlab

ENV PATH="/app/.venv/bin:$PATH"

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import json, os, urllib.request; response = urllib.request.urlopen('http://127.0.0.1:%d/api/health' % int(os.getenv('PORT', '8000')), timeout=2); assert json.load(response)['status'] == 'ok'"]

CMD ["uvicorn", "splitlab.api:app", "--host", "0.0.0.0", "--port", "8000"]
