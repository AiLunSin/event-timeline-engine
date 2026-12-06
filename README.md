# EventTimelineEngine

> Turn multi-source news feeds and hot-search lists into deduplicated, clustered, source-linked event timelines.

[![CI](https://github.com/AiLunSin/event-timeline-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/AiLunSin/event-timeline-engine/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

EventTimelineEngine 是一个多源互联网事件整理引擎。它把 RSS、中文平台热搜等信息流标准化，复用 Chronicle 的 MinHash LSH 去重、HDBSCAN 聚类与时间线能力，并通过 FastAPI 暴露事件簇、时间线与采集器状态。

项目基于 [Chronicle 0.2.0](https://github.com/dukeblue1994-glitch/chronicle) 的 MIT 代码，保留其核心算法，新增可插拔采集器、百度热搜、多源时间线、采集状态与部署能力。

## 核心特性

- 可插拔采集器：`BaseCollector` 只负责取数与标准化，不写数据库、不做聚类。
- 多源 RSS：多个 RSS/Atom feed，单源失败隔离、超时、重试、可选全文提取。
- 中文热搜：百度热搜默认启用；微博热搜作为默认关闭的实验性适配器。
- 原流水线复用：MinHash LSH 去重、HDBSCAN 聚类、层次聚类回退、SQLite 持久化。
- 多源时间线：近重复文档映射到代表文档簇，不会因去重从时间线消失。
- 中文适配：CJK 3-gram MinHash 与 TF-IDF 字符 n-gram；语义模型可选。
- 可观测：`/sources` 返回每个采集器的最近运行状态，`/health` 返回数据库状态。
- 轻量部署：`docker compose up --build` 启动 API、采集器与调度器。
- 可选 LLM 摘要：OpenAI 兼容接口，默认关闭，无密钥自动回退抽取式摘要。

## 架构

```mermaid
flowchart LR
  CFG[".env / Settings"] --> REG["CollectorRegistry"]
  REG --> HOT["Baidu hot search\nWeibo experimental"]
  REG --> RSS["RSS / Atom"]
  HOT --> RUN["CollectorRunner"]
  RSS --> RUN
  RUN --> DB[("SQLite\ndocs\nsource_runs")]
  DB --> PIPE["Clustering pipeline"]
  SCH["Scheduler"] --> PIPE
  PIPE --> DEDUP["MinHash LSH"]
  DEDUP --> EMB["TF-IDF / SBERT"]
  EMB --> CLUSTER["HDBSCAN\nfallback: agglomerative"]
  CLUSTER --> DB2[("clusters")]
  DB2 --> API["FastAPI"]
  DB --> API
  API --> OUT["/health\n/sources\n/events\n/events/{id}/timeline"]
```

采集器只产出 `RawDocument`。runner 负责优先级、限频、超时、失败隔离和 `source_runs` 持久化。聚类调度器独立运行，核心算法不感知平台。

## 快速开始

### 本地运行

要求 Python 3.11+。

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

python -m pip install -e ".[dev]"
cp .env.example .env
```

Windows 使用 `Copy-Item .env.example .env`。

在三个终端中分别启动：

```bash
chronicle-api
chronicle-collector
chronicle-scheduler
```

打开：

- API 文档：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/health`
- 事件列表：`http://127.0.0.1:8000/events`

默认 `.env.example` 使用 TF-IDF，不需要下载模型。SQLite 文件默认位于 `data/chronicle.db`。

### Docker Compose

要求 Docker Compose 2.24+，以支持可选的 `env_file`。

```bash
docker compose up --build
```

API 默认只绑定 `127.0.0.1:8000`，数据保存在命名卷 `chronicle-data`。首次启动由 `init` 服务执行 schema 迁移。

```bash
curl http://127.0.0.1:8000/health
curl "http://127.0.0.1:8000/events?limit=5"
```

自定义配置：

```bash
cp .env.example .env
docker compose up --build
```

停止并保留数据：

```bash
docker compose down
```

停止并删除数据卷：

```bash
docker compose down -v
```

## 部署

### Render（免费实例，一键）

仓库内置 [`render.yaml`](./render.yaml) Blueprint：Render Dashboard → **New → Blueprint** → 选择本仓库 → **Apply** 即可。

单容器内同时运行采集器、聚类调度与 API（见 [`deploy/entrypoint.sh`](./deploy/entrypoint.sh)），端口读取平台注入的 `$PORT`。

**免费实例的限制，部署前请知悉**：

- 15 分钟无流量后休眠，首次访问需 30–60 秒冷启动；
- 文件系统临时，SQLite 数据在重启后清空（重新采集即可恢复）；
- 采集间隔默认放慢到 300 秒，避免被外部站点限流。

部署后访问 `https://<服务名>.onrender.com/docs` 查看交互式 API 文档。

### Docker（自建）

```bash
docker build -t event-timeline-engine .
docker run -p 8000:8000 event-timeline-engine            # 采集 + 调度 + API
docker run -p 8000:8000 event-timeline-engine chronicle-api   # 只跑 API
```

## 配置

完整配置见 [`.env.example`](.env.example)。常用项：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `CHRONICLE_DB_PATH` | `data/chronicle.db` | SQLite 路径 |
| `CHRONICLE_API_HOST` | `0.0.0.0` | API 监听地址 |
| `CHRONICLE_API_PORT` | `8000` | API 端口 |
| `CHRONICLE_RSS_ENABLED` | `true` | RSS 总开关 |
| `CHRONICLE_RSS_FEEDS` | 两个示例 feed | JSON 数组 |
| `CHRONICLE_RSS_MIN_INTERVAL` | `300` | RSS 最小采集间隔秒 |
| `CHRONICLE_BAIDU_HOT_ENABLED` | `true` | 百度热搜开关 |
| `CHRONICLE_BAIDU_HOT_MIN_INTERVAL` | `300` | 百度热搜最小间隔秒 |
| `CHRONICLE_WEIBO_HOT_ENABLED` | `false` | 微博实验性开关 |
| `CHRONICLE_CLUSTER_MIN_SIZE` | `3` | 最小簇大小 |
| `CHRONICLE_CLUSTER_BATCH_SIZE` | `400` | 单次聚类文档数 |
| `CHRONICLE_DEDUP_THRESHOLD` | `0.85` | MinHash Jaccard 阈值 |
| `CHRONICLE_EMBEDDING_BACKEND` | `tfidf` | `tfidf`、`auto` 或 `semantic` |
| `CHRONICLE_LLM_ENABLED` | `false` | 可选 LLM 摘要开关 |
| `CHRONICLE_LLM_API_KEY` | 空 | 只从环境变量读取，禁止提交 |

`CHRONICLE_RSS_FEEDS` 必须是 JSON 数组：

```dotenv
CHRONICLE_RSS_FEEDS=["https://example.com/feed.xml","https://example.org/rss"]
```

语义模式需要安装可选依赖：

```bash
python -m pip install -e ".[embeddings]"
```

中文为主的部署可设置：

```dotenv
CHRONICLE_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
CHRONICLE_EMBEDDING_BACKEND=semantic
```

## API 示例

### `/health`

```bash
curl http://127.0.0.1:8000/health
```

```json
{
  "ok": true,
  "status": "ok",
  "version": "0.1.0",
  "database": {
    "ok": true,
    "schema_version": 4
  }
}
```

数据库不可用时返回 HTTP 200 与 `status=degraded`。`/ready` 在数据库不可用时返回 503。

### `/sources`

```bash
curl http://127.0.0.1:8000/sources
```

```json
{
  "collectors": [
    {
      "name": "baidu_hot",
      "kind": "hot",
      "priority": 10,
      "enabled": true,
      "experimental": false,
      "description": "Baidu hot search",
      "health": true,
      "last_run": {
        "status": "ok",
        "last_started_at": 1762950000,
        "last_finished_at": 1762950002,
        "last_success_at": 1762950002,
        "docs_fetched": 30,
        "docs_stored": 30,
        "duration_ms": 2100,
        "warnings": [],
        "error": null,
        "consecutive_failures": 0
      }
    }
  ]
}
```

### `/events`

```bash
curl "http://127.0.0.1:8000/events?sort_by=score&limit=5"
```

```json
[
  {
    "cluster_id": "ev-abc123",
    "n_docs": 3,
    "score": 0.91,
    "summary": "Acme announced the X1 sensor.",
    "sample": [
      {
        "title": "Acme launches X1 sensor",
        "url": "https://example.com/x1"
      }
    ],
    "first_seen": 1762940000,
    "last_seen": 1762950000,
    "sources": ["baidu_hot", "rss:example.com"]
  }
]
```

支持参数：`limit`、`offset`、`min_docs`、`sort_by=size|score|latest`、`q`、`source`、`since`、`until`。

### `/events/{id}/timeline`

```bash
curl "http://127.0.0.1:8000/events/ev-abc123/timeline"
```

```json
{
  "cluster_id": "ev-abc123",
  "summary": "Acme announced the X1 sensor.",
  "docs": [
    {
      "id": 1,
      "source": "rss:example.com",
      "title": "Acme launches X1 sensor",
      "url": "https://example.com/x1",
      "text": "Acme announced the X1 sensor.",
      "ts": 1762940000,
      "score": 0.91,
      "raw_meta": {
        "feed_title": "Example Tech Feed",
        "collector": "rss",
        "fetched_at": 1762940100
      }
    }
  ]
}
```

时间线按 `(ts, id)` 升序返回。

## 新增采集器

只需实现接口并注册，不需要修改核心聚类逻辑。

```python
from collectors.base import BaseCollector, RawDocument


class ExampleCollector(BaseCollector):
    source_name = "example"
    kind = "other"
    priority = 50
    min_interval = 600

    def fetch(self) -> list[RawDocument]:
        self.clear_warnings()
        return [
            RawDocument(
                title="Example item",
                url="https://example.com/item/1",
                content="Example content.",
                source="example",
                raw_meta={"collector": "example"},
            )
        ]
```

在 `collectors/registry.py` 注册，并在 `chronicle/config.py` 增加开关。完整步骤、测试模板与合规要求见 [采集器扩展指南](docs/collector-guide.md)。

## 合规说明

- 只采集公开页面或公开接口，不采集登录后内容、Cookie 或个人信息。
- 不绕过验证码、登录、付费墙或反爬。
- 运行前检查 robots.txt；被禁止时记录 `blocked` 并停止。
- 默认最小采集间隔 300 秒；使用真实项目 User-Agent。
- 微博适配器默认关闭，原因是公开接口 403 且 robots.txt 对通用 UA 禁止。
- 平台条款与当地法律由使用者自行确认。

完整说明见 [合规文档](docs/compliance.md)。

## 测试与质量

```bash
ruff check chronicle apps collectors tests scripts
black --check chronicle apps collectors tests scripts
mypy chronicle apps collectors scripts
pytest -q
```

测试全部使用 fixture 或 `httpx.MockTransport`，不依赖实时网络。实时冒烟测试标记为 `live`，默认跳过：

```bash
pytest -q -m live
```

CI 覆盖：

- Ruff、Black、mypy。
- Python 3.11、3.12、3.13，Windows 与 macOS 3.12。
- Docker 构建、Compose 配置、API 启动与 `/health`。
- `pip-audit` 与密钥/大文件扫描。

## 项目结构

```text
apps/                 FastAPI、采集服务、聚类调度器
chronicle/            Chronicle 核心：配置、存储、去重、聚类、嵌入、摘要
collectors/           RawDocument、BaseCollector、registry、runner、RSS、百度、微博
docs/                 需求、技术方案、采集器指南、合规、阶段报告
tests/                核心测试、采集器 mock 测试、多源流水线测试
Dockerfile            多阶段构建
docker-compose.yml    init、api、collector、scheduler
.env.example          全部配置示例
```

## 已知限制

- 事件 ID 由簇内代表文档 ID 生成，成员变化会产生新 ID；尚未引入稳定事件表。
- 聚类只处理最近 `CHRONICLE_CLUSTER_BATCH_SIZE` 篇文档。
- SQLite 适合单机与中小规模；更大规模需要 PostgreSQL 或外部任务队列。
- 百度热搜只提供标题与排名，不提供正文，中文事件聚类质量受输入长度限制。
- 微博适配器默认不可用，仅保留解析与合规检查路径。
- API 无鉴权，默认只应绑定本机或放在自有访问控制之后。
- 不做前端、用户系统、多租户与推送。

## 贡献

欢迎提交 Issue 与 Pull Request。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) 与 [SECURITY.md](SECURITY.md)。

## License 与上游致谢

本项目使用 MIT License。基线来自 [Chronicle 0.2.0](https://github.com/dukeblue1994-glitch/chronicle)，Copyright (c) 2025 Nick Anderson。新增代码 Copyright (c) 2026 EventTimelineEngine contributors。完整许可见 [LICENSE](LICENSE)。
