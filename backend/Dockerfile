# Multi-stage, pinned, non-root backend image for ReconFlow (Module 26)
ARG PYTHON_IMAGE=python:3.12.10-slim
FROM ${PYTHON_IMAGE} AS build

ENV PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app
RUN python -m venv /opt/venv

COPY backend/pyproject.toml backend/pyproject.toml
COPY ml/pyproject.toml ml/pyproject.toml
COPY backend/src backend/src
COPY ml/src ml/src
COPY ml/prompts ml/prompts
RUN pip install --upgrade pip && pip install ./backend ./ml

FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/backend/src:/app/ml/src \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app/backend
RUN addgroup --system app && adduser --system --ingroup app app

COPY --from=build --chown=app:app /opt/venv /opt/venv
COPY --chown=app:app backend/src ./src
COPY --chown=app:app backend/alembic.ini ./
COPY --chown=app:app backend/migrations ./migrations
COPY --chown=app:app backend/data/samples ./data/samples
COPY --chown=app:app ml/src /app/ml/src
COPY --chown=app:app ml/prompts /app/ml/prompts
COPY --chown=app:app docs /app/docs

RUN mkdir -p /app/database/chroma /app/logs && chown -R app:app /app/database /app/logs

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
