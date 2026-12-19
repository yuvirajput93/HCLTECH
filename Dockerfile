# One container: FastAPI serves both the API and the built React UI (same origin).

# ---- 1. Build the React frontend ----------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python app ------------------------------------------------------------------
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    TICKETS_PATH=/app/data/tickets.json \
    EXAMPLES_PATH=/app/data/new_tickets_example.json \
    STATIC_DIR=/app/frontend/dist \
    MODEL_CACHE_DIR=/app/.cache/fastembed

# Dependencies first (cached layer), then the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# Bake the embedding model into the image: no download on cold start (test O-5).
RUN python -c "from hcltech.config import Settings; from hcltech.core.semantic import FastEmbedder; \
s = Settings.from_env(); FastEmbedder(s.model_name, s.model_cache_dir).embed(['warm-up'])"

COPY data ./data
COPY --from=frontend /ui/dist ./frontend/dist

# App Runner routes traffic to the configured container port (8080).
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn hcltech.app:create_app --factory --host 0.0.0.0 --port ${PORT:-8080}"]
