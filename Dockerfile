FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1
WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE ./
COPY chronicle ./chronicle
COPY apps ./apps
COPY collectors ./collectors

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHRONICLE_DB_PATH=/app/data/chronicle.db

RUN addgroup --system etl \
    && adduser --system --ingroup etl etl

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
RUN mkdir -p /app/data && chown -R etl:etl /app/data

USER etl
EXPOSE 8000
CMD ["chronicle-api"]
