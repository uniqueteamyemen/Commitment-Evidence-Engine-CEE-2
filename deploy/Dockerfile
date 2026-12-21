FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Configurable PyPI index so slow/flaky regions can build against a mirror.
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}

WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY src ./src
COPY migrations ./migrations

RUN python -m pip install --upgrade pip \
    && python -m pip install -e ".[backend,extraction,remote]"

RUN useradd --create-home --uid 10001 cee \
    && mkdir -p /data/artifacts \
    && chown -R cee:cee /data
USER cee
EXPOSE 8000

CMD ["uvicorn", "cee.api.app:create_production_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
