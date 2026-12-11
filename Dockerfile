FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.13-slim-bookworm AS runtime

COPY --from=uv /uv /uvx /usr/local/bin/
# The Replicate chat integration is locked to an upstream Git commit.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# Cache locked dependencies separately from application changes.
# https://docs.astral.sh/uv/guides/integration/docker/#intermediate-layers
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY migrations/application ./migrations/application
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

RUN groupadd --gid 10001 harness \
    && useradd --uid 10001 --gid harness --create-home harness \
    && mkdir -p /app/data/artifacts \
    && chown -R harness:harness /app/data
USER harness
EXPOSE 8000
CMD ["self-healing-api", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS checks
USER root
ENV RUFF_CACHE_DIR=/tmp/ruff-cache
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --group dev --no-editable
COPY tests ./tests
USER harness
CMD ["pytest", "tests/unit", "-q", "-p", "no:cacheprovider"]

# Keep the default image focused on running the application.
FROM runtime AS production
