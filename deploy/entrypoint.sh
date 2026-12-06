#!/bin/sh
# 单容器演示启动脚本（Render / Railway / Fly 等免费实例用）。
# docker-compose 走各自独立的 command，不会用到这里。
set -e

# 1) 初始化数据库 schema —— 等价于 docker-compose 里的 init 服务
python -c "from chronicle.storage import db; db.connect().close()" || true

# 2) 平台注入的 $PORT 映射到应用配置（本地 docker run 时回落到 8000）
export CHRONICLE_API_PORT="${PORT:-8000}"

# 3) 免费实例只有一个进程槽：采集 + 聚类调度 + API 同容器运行
chronicle-collector &
chronicle-scheduler &

# API 作为前台进程，容器生命周期跟随它
exec chronicle-api
