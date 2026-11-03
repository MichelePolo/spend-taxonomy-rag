FROM ghcr.io/astral-sh/uv:0.12.5 AS uv
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY src/ src/

FROM base AS test
COPY tests/ tests/
COPY fixtures/ fixtures/
COPY scripts/ scripts/
COPY config/ config/
CMD ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]

FROM base AS api
COPY --from=uv /uv /usr/local/bin/uv
COPY scripts/run_corpus.py scripts/run_corpus.py
COPY pyproject.toml uv.lock ./
ARG INSTALL_ANALYTICS=false
ARG INSTALL_INGESTION=false
RUN set -- --extra api; \
    if [ "$INSTALL_ANALYTICS" = "true" ]; then set -- "$@" --extra analytics; fi; \
    if [ "$INSTALL_INGESTION" = "true" ]; then set -- "$@" --extra ingestion; fi; \
    uv sync --frozen --no-dev "$@" --no-editable
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app \
    && mkdir -p /app/data && chown app:app /app/data
ENV PATH="/app/.venv/bin:$PATH"
USER app
EXPOSE 8000
CMD ["uvicorn", "spend_rag.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
