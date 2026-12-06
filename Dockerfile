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
COPY deploy/entrypoint.sh /usr/local/bin/etl-entrypoint.sh
RUN mkdir -p /app/data \
    && chown -R etl:etl /app/data \
    && chmod 755 /usr/local/bin/etl-entrypoint.sh

USER etl
EXPOSE 8000

# 默认启动「采集 + 调度 + API」的单容器演示栈（读取 $PORT）。
# docker-compose 通过各自的 command 覆盖，不受影响；
# 只跑 API：docker run ... chronicle-api
CMD ["sh", "/usr/local/bin/etl-entrypoint.sh"]
