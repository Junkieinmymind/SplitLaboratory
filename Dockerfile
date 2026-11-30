# syntax=docker/dockerfile:1.7
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project

COPY src ./src
COPY data ./data

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

RUN useradd --create-home appuser \
    && mkdir -p /app/.splitlab \
    && chown -R appuser:appuser /app/.splitlab

ENV PATH="/app/.venv/bin:$PATH"

USER appuser

EXPOSE 8000

CMD ["uvicorn", "splitlab.api:app", "--host", "0.0.0.0", "--port", "8000"]
