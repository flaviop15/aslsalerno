# syntax=docker/dockerfile:1
FROM python:3.12-slim

# uv: fast, reproducible installs straight from uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# - bytecode compilation for faster cold starts
# - copy (not symlink) packages so they survive without the uv cache layer
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first, in their own layer, for better build caching.
# Only re-runs when pyproject.toml or uv.lock change, not on every code edit.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# App code (everything not excluded by .dockerignore)
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Use the venv directly; no need to prefix commands with `uv run`.
ENV PATH="/app/.venv/bin:$PATH"

# App Runner sends traffic to port 8080 by default.
EXPOSE 8080

CMD ["sh", "-c", "alembic upgrade head && uvicorn src.api:app --host 0.0.0.0 --port 8080"]
