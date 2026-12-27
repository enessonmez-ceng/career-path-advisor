# Build context: repository root (the app reads ../data at runtime)
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    CHROMA_DB_PATH=/var/lib/career-path-advisor/chroma

WORKDIR /app/backend

# Dependencies first, so code changes do not reinstall them
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY data/ /app/data/
COPY backend/ ./

RUN useradd --create-home --uid 1000 app \
    && mkdir -p "$CHROMA_DB_PATH" \
    && chown -R app "$CHROMA_DB_PATH"
USER app

ENV PATH="/app/backend/.venv/bin:$PATH"
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
