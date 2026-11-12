# EventTimelineEngine 技术方案

## 0. 文档信息

| 项目 | 内容 |
| --- | --- |
| 文档版本 | v1.0 |
| 对应需求 | `docs/requirements.md` v1.1 |
| 基线 | Chronicle 0.2.0，main tree `3ff37b2a597d865dff027dc019f77d08ac78911e` |
| 目标版本 | v0.1.0 MVP |
| 文档状态 | 已实现（2026-11-12），待外部 Docker 与 CI 验证 |
| 日期 | 2026-11-12 |

本方案只描述设计与实施路径，不代表代码已经实现。所有“通过”“已验证”结论必须在 T0 之后以实际命令输出为准。

---

## 1. 设计摘要

1. 保留 Chronicle 的 `chronicle/` 核心包、SQLite schema、MinHash LSH 去重、HDBSCAN 聚类、层次聚类回退、抽取式摘要和 FastAPI 事件 API。
2. 新增独立的 `collectors/` 包。采集器只负责取数与标准化，不写数据库、不做聚类。
3. 新增 `CollectorRegistry` 与 `CollectorRunner`。配置决定启用哪些采集器，runner 负责优先级、限频、超时、失败隔离和采集状态。
4. P0 采集器为多源 RSS 与百度热搜。微博热搜作为默认关闭的实验性适配器，原因见 FR-4 与第 5.6 节。
5. 流水线增加“重复文档映射”：近重复文档不再被直接丢弃，而是映射到代表文档所属事件簇，从而同时满足去重效率和跨来源时间线。
6. SQLite schema 从 v3 升级到 v4，新增 `docs.raw_meta` 与 `source_runs`，保持自动迁移和事务回滚。
7. API 增强 `/health` 与 `/sources`，保留 `/events`、`/events/{id}`、`/events/{id}/timeline` 的现有语义。
8. 测试全部离线。HTTP 使用 `httpx.MockTransport`，采集器使用固定 fixture，实时冒烟测试标记为 `live` 并默认跳过。
9. Docker 使用多阶段构建、非 root 用户、命名数据卷和一次性 `init` 服务。CI 负责 Docker 构建与启动冒烟。

---

## 2. 基线审计

### 2.1 审计范围

对 Chronicle 上游 main 分支做了静态审阅，读取了以下文件：

- `README.md`、`pyproject.toml`、`.env.example`、`Dockerfile`、`docker-compose.yml`
- `chronicle/config.py`、`chronicle/storage/db.py`、`chronicle/cluster/algos.py`、`chronicle/cluster/pipeline.py`
- `chronicle/nlp/embedding.py`、`chronicle/timeline/summarize.py`、`chronicle/cli.py`
- `apps/api/main.py`、`apps/collector/run.py`、`apps/scheduler/run.py`
- `.github/workflows/ci.yml`、`tests/conftest.py`、`tests/test_api.py`、`tests/test_db.py`、`tests/test_release_regressions.py`

本机未运行上游测试。原因：当前工作区为空 Git 仓库，且 Agent shell 的出站 HTTPS 被环境阻断，无法直接克隆。T0 必须先解决基线导入。

### 2.2 现有能力

| 模块 | 现有行为 |
| --- | --- |
| `chronicle/config.py` | Pydantic Settings，`CHRONICLE_` 前缀，`.env` 支持，数据库路径、采集、聚类、去重、嵌入、摘要、日志配置 |
| `chronicle/storage/db.py` | SQLite WAL，schema v3，`docs`、`vectors`、`clusters` 三表，事务迁移，`ON CONFLICT(source, external_id)` upsert |
| `apps/collector/run.py` | 硬编码 Hacker News 采集，异步 httpx，文章正文 readability 提取，循环间隔与连续失败冷却 |
| `chronicle/cluster/algos.py` | MinHash LSH 候选加精确 Jaccard 去重；HDBSCAN，导入失败时 Agglomerative 回退；零向量与最小簇规则 |
| `chronicle/cluster/pipeline.py` | 取最近 N 篇，标题去重，嵌入 `title + text`，聚类，按文档 ID 生成 `ev-<hash>`，批量替换 assignments |
| `chronicle/nlp/embedding.py` | Sentence-Transformers 可选，TF-IDF 回退，批次归一化 |
| `chronicle/timeline/summarize.py` | 基于 TF-IDF 句子打分的抽取式摘要 |
| `apps/api/main.py` | `/`、`/health`、`/ready`、`/stats`、`/events`、`/events/{id}`、`/events/{id}/timeline` |
| `apps/scheduler/run.py` | 按 `CHRONICLE_CLUSTER_SCHEDULE` 周期执行 `run_batch` |
| 测试 | 7 个测试文件，默认 TF-IDF，覆盖算法、API、数据库、嵌入、摘要、迁移回归、离线 demo |
| CI | Ruff、Black、mypy、pytest 多 Python/OS 矩阵、构建、pip-audit |
| 部署 | 单阶段 Dockerfile，Compose 三服务共享 SQLite 卷 |

### 2.3 与需求的差距

| 需求 | 基线现状 | 差距 |
| --- | --- | --- |
| FR-2 可插拔采集器 | 采集逻辑硬编码在 `apps/collector/run.py` | 无 `RawDocument`、无 `BaseCollector`、无 registry |
| FR-3 RSS | 无 | 需要新采集器、feed 解析、失败隔离、测试 fixture |
| FR-4 中文热搜 | 无 | 需要新采集器、robots 检查、限频、解析容错 |
| FR-5 流水线接入 | 已去重、聚类、时间线 | 去重会丢弃近重复文档，跨来源时间线会缺文档；中文 token 化不足 |
| FR-6 API | 已有 `/health`、`/events`、`/timeline` | `/health` 不含数据库状态；无 `/sources`；无采集状态持久化 |
| FR-7 LLM 摘要 | 仅抽取式 | 无 LLM 开关与回退 |
| FR-8 配置与部署 | 有 `.env.example`、Docker、Compose | 需新增采集配置、init 服务、可选 `env_file`、健康检查 |
| 开源治理 | 有 LICENSE、CONTRIBUTING、发布 workflow | 发布 workflow 指向上游 PyPI，必须移除或改写；Issue/PR 模板缺失 |

### 2.4 基线保留策略

- 保留包名 `chronicle`，避免重命名导致核心代码和测试大面积改动。
- 发行包名改为 `event-timeline-engine`，版本 `0.1.0`。
- 保留 `chronicle-api`、`chronicle-collector`、`chronicle-scheduler`、`chronicle-cluster` 入口，降低迁移成本。
- 保留上游 MIT LICENSE 的原始版权声明，新增项目版权行。
- 保留原有测试文件，只做必要的版本号、schema 版本和新增行为适配。
- 删除上游专用发布 workflow 与未使用图片，避免误发布到 `chronicle-events`。

---

## 3. 目标架构

### 3.1 组件图

```mermaid
flowchart LR
  ENV[".env / 环境变量"] --> CFG["Settings"]
  CFG --> REG["CollectorRegistry"]
  REG --> HOT["baidu_hot\nweibo_hot（实验性）"]
  REG --> RSS["rss"]
  HOT --> RUN["CollectorRunner\n优先级 / 限频 / 超时 / 隔离"]
  RSS --> RUN
  RUN -->|"RawDocument 标准化"| DB[("SQLite\ndocs\nsource_runs")]
  DB --> PIPE["run_batch"]
  SCH["Scheduler\n默认 300s"] --> PIPE
  PIPE --> DEDUP["MinHash LSH\n近重复识别"]
  DEDUP --> EMB["TF-IDF / SBERT\n向量化"]
  EMB --> CLUSTER["HDBSCAN\n层次聚类回退"]
  CLUSTER --> DB2[("clusters")]
  DB2 --> API["FastAPI"]
  DB --> API
  API --> OUT["/health\n/sources\n/events\n/events/{id}/timeline"]
```

### 3.2 采集与聚类时序

```mermaid
sequenceDiagram
  participant R as CollectorRunner
  participant S as source_runs
  participant C as Collector
  participant D as docs
  participant P as run_batch
  R->>S: 读取上次运行时间与连续失败数
  R->>R: 按 priority 排序，筛选到期采集器
  R->>C: fetch()
  C-->>R: list[RawDocument]
  R->>D: upsert(source, external_id)
  R->>S: upsert 本次状态
  Note over P: 独立调度器周期运行
  P->>D: 读取最近 N 篇
  P->>P: 去重、映射重复文档、嵌入、聚类
  P->>S: 不修改采集状态
```

### 3.3 职责边界

| 层 | 负责 | 不负责 |
| --- | --- | --- |
| `collectors/` | HTTP、解析、标准化、robots、限频、来源内错误 | 数据库写入、去重、聚类、事件 ID |
| `CollectorRunner` | 调度、优先级、超时、失败隔离、状态持久化 | 平台解析细节 |
| `chronicle/cluster/` | 去重、向量化、聚类、事件 ID | 平台配置、HTTP |
| `chronicle/storage/` | schema、upsert、查询、迁移 | 业务解析 |
| `apps/api/` | 查询、序列化、错误映射 | 采集、聚类计算 |
| `apps/scheduler/` | 周期触发 `run_batch` | 采集 |

### 3.4 设计原则

1. 平台逻辑只在 `collectors/`。`chronicle/*` 不导入任何具体平台模块。
2. 采集器不写数据库。runner 是唯一写入入口。
3. 默认离线可测。所有网络调用可注入 `httpx.Client` 或 `transport`。
4. 单源失败不阻塞其他源。错误写入状态并在日志中带 source 上下文。
5. 默认配置不下载模型、不依赖付费服务。
6. 核心算法只做输入适配和编排小改，不替换 MinHash LSH、HDBSCAN、时间线语义。
7. API 只做增量字段，不移除既有字段。

---

## 4. 目标目录结构

```text
event-timeline-engine/
├── apps/
│   ├── api/main.py                    [改] /health、/sources、/timeline
│   ├── collector/run.py               [改] 改为 CollectorRunner 入口
│   └── scheduler/run.py               [保留]
├── chronicle/
│   ├── __init__.py                    [改] 版本 0.1.0
│   ├── config.py                      [改] 采集、热搜、LLM 配置
│   ├── cli.py                         [保留/小改]
│   ├── cluster/
│   │   ├── algos.py                   [改] CJK MinHash token
│   │   └── pipeline.py                [改] 重复文档映射
│   ├── nlp/embedding.py               [改] CJK TF-IDF
│   ├── storage/db.py                  [改] schema v4
│   └── timeline/summarize.py          [改] 可选 LLM 摘要
├── collectors/                        [新]
│   ├── __init__.py
│   ├── base.py                        RawDocument、BaseCollector、URL 工具
│   ├── errors.py                      CollectorError、RobotsDeniedError
│   ├── registry.py                    注册表与配置构建
│   ├── rss.py                         RSS/Atom 采集器
│   ├── baidu.py                       百度热搜采集器
│   ├── weibo.py                       微博热搜实验性适配器
│   └── runner.py                      调度、限频、状态持久化
├── tests/
│   ├── collectors/
│   │   ├── conftest.py
│   │   ├── fixtures/
│   │   │   ├── rss_rss2.xml
│   │   │   ├── rss_atom.xml
│   │   │   ├── baidu_hot.json
│   │   │   └── weibo_hot.json
│   │   ├── test_base.py
│   │   ├── test_registry.py
│   │   ├── test_rss.py
│   │   ├── test_baidu.py
│   │   └── test_weibo.py
│   ├── test_collector_runner.py      [新]
│   ├── test_multisource_pipeline.py  [新]
│   ├── test_sources_api.py           [新]
│   ├── test_llm_summary.py           [新]
│   ├── test_api.py                   [改]
│   ├── test_db.py                    [改]
│   ├── test_release_regressions.py   [改]
│   ├── test_algos.py                 [改]
│   └── test_embedding.py             [改]
├── docs/
│   ├── requirements.md
│   ├── technical-design.md
│   ├── implementation-plan.md
│   ├── collector-guide.md
│   ├── compliance.md
│   └── final-report.md               T11 生成
├── scripts/
│   └── check_secrets.py
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml
│   │   ├── feature_request.yml
│   │   ├── collector_request.yml
│   │   └── config.yml
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       └── ci.yml                     [重写]
├── .dockerignore
├── .env.example
├── .gitignore
├── CHANGELOG.md
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── Dockerfile
├── LICENSE
├── README.md
├── SECURITY.md
├── docker-compose.yml
├── pyproject.toml
└── requirements.txt
```

---

## 5. 采集器设计

### 5.1 RawDocument

```python
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


_TRACKING_PREFIXES = ("utm_", "spm", "from", "fbclid", "gclid")


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIXES)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), "")
    )


def derive_external_id(source: str, url: str) -> str:
    identity = f"{source}\n{canonicalize_url(url)}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


class RawDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    url: str
    content: str = ""
    published_at: datetime | None = None
    source: str = Field(min_length=1, max_length=100)
    raw_meta: dict[str, Any] = Field(default_factory=dict)
    external_id: str | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parts = urlsplit(value.strip())
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        return value.strip()

    @field_validator("published_at")
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def resolved_external_id(self) -> str:
        return self.external_id or derive_external_id(self.source, self.url)

    def to_doc_row(self, *, fetched_at: int) -> dict[str, Any]:
        published = self.published_at
        ts = int(published.timestamp()) if published else fetched_at
        meta = {
            **self.raw_meta,
            "source": self.source,
            "fetched_at": fetched_at,
        }
        return {
            "source": self.source,
            "external_id": self.resolved_external_id(),
            "title": self.title.strip(),
            "url": self.url,
            "text": (self.content or self.title).strip(),
            "ts": ts,
            "raw_meta": meta,
        }
```

要点：

- `extra="forbid"` 防止采集器偷偷塞入未定义字段。
- `published_at` 统一为 UTC。无发布时间时用采集时间。
- `external_id` 是来源内稳定 ID。RSS 优先使用 entry `id`/`guid`；百度使用标题与日期桶的哈希；缺省使用规范化 URL。
- `to_doc_row()` 是采集器到存储层的唯一映射，runner 不重复解释平台字段。
- `raw_meta.source` 由 `RawDocument` 写入；runner 额外写入 `raw_meta.collector`，值为 `collector.source_name`，便于区分 `rss` 采集器下的不同 feed。
- 空标题在采集器解析阶段跳过，不进入 Pydantic 校验。

### 5.2 BaseCollector

```python
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from chronicle.config import Settings


class BaseCollector(ABC):
    source_name: ClassVar[str]
    kind: ClassVar[Literal["hot", "rss", "other"]] = "other"
    priority: ClassVar[int] = 50
    min_interval: int = 300
    experimental: ClassVar[bool] = False

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.last_warnings: list[str] = []
        self.enabled = True

    @abstractmethod
    def fetch(self) -> list[RawDocument]:
        """Return normalized documents. Must not write to the database."""

    def health_check(self) -> bool:
        """Configuration-level check only. No network I/O."""
        return self.enabled
```

约定：

1. `fetch()` 同步。实现内部可以使用 `httpx.Client`、`time.sleep`、`urllib.robotparser`。
2. 单个条目失败时记录 `last_warnings` 并继续。整体不可用时抛出 `CollectorError`。
3. `fetch()` 开始时必须清空 `last_warnings`。
4. `health_check()` 不访问网络，供 `/sources` 快速调用。
5. 采集器不提交、不写库、不修改全局 settings。
6. 构造函数只做配置校验，不发请求。
7. `enabled` 是实例属性。子类在 `super().__init__()` 后根据配置设置；RSS feeds 为空或总开关关闭时设为 `false`。

### 5.3 Registry

```python
from __future__ import annotations

from collections.abc import Callable
from typing import TypeAlias

from chronicle.config import Settings
from collectors.base import BaseCollector

CollectorFactory: TypeAlias = Callable[[Settings], BaseCollector]


class CollectorRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, CollectorFactory] = {}

    def register(self, name: str, factory: CollectorFactory) -> None:
        if name in self._factories:
            raise ValueError(f"collector already registered: {name}")
        self._factories[name] = factory

    def build_all(self, settings: Settings) -> list[BaseCollector]:
        collectors = [factory(settings) for factory in self._factories.values()]
        return sorted(collectors, key=lambda item: (item.priority, item.source_name))

    def build_enabled(self, settings: Settings) -> list[BaseCollector]:
        return [
            collector for collector in self.build_all(settings) if collector.enabled
        ]
```

`collectors/registry.py` 提供 `build_default_registry()`，注册：

- `rss` -> `RSSCollector`
- `baidu_hot` -> `BaiduHotCollector`
- `weibo_hot` -> `WeiboHotCollector`

`enabled` 由子类根据 settings 设置。核心 `chronicle/*` 不导入 registry。`apps/api/main.py` 使用 `build_all()` 展示全部注册项；`apps/collector/run.py` 使用 `build_enabled()` 只运行启用项。

配置开关：

| 采集器 | 开关 | 默认 |
| --- | --- | --- |
| RSS | `CHRONICLE_RSS_ENABLED` | `true`，但 `CHRONICLE_RSS_FEEDS` 为空时 `enabled=false` |
| 百度热搜 | `CHRONICLE_BAIDU_HOT_ENABLED` | `true` |
| 微博热搜 | `CHRONICLE_WEIBO_HOT_ENABLED` | `false` |

RSS 在 feeds 为空时是否进入 registry？两种选择：

- 进入 registry 但 `enabled=false`，`/sources` 显示未配置。
- 不进入 registry，`/sources` 看不到。

选择第一种：保留可见性。`build_all()` 会构造它，`/sources` 显示 `enabled=false`、`health=false`；`build_enabled()` 不会把它交给 runner，状态为 `skipped`。

### 5.4 CollectorRunner

```python
class CollectorRunner:
    def __init__(self, settings, registry, conn_factory=db.connect):
        ...

    def run_once(self) -> list[SourceRunResult]:
        now = int(time.time())
        runs: list[SourceRunResult] = []
        for collector in self.collectors:
            previous = self.source_runs.get(collector.source_name)
            if not self._is_due(collector, previous, now):
                continue
            if self._in_cooldown(previous, now):
                continue
            runs.append(self._run_collector(collector, now))
        return runs

    def loop_forever(self) -> None:
        ...
```

`_run_collector` 流程：

1. 记录 `started_at`，清空 `last_warnings`。
2. 用 `ThreadPoolExecutor(max_workers=1)` 执行 `collector.fetch()`，`future.result(timeout=settings.collector_run_timeout)`。
3. 捕获 `RobotsDeniedError` -> `blocked`。
4. 捕获 `CollectorError` 或其他异常 -> `error`，错误摘要截断 500 字符。
5. 成功时遍历 `RawDocument`：
   - 跳过空标题。
   - `row = doc.to_doc_row(fetched_at=now)`。
   - 写入 `row["raw_meta"]["collector"] = collector.source_name`。
   - 批次内按 `(source, external_id)` 去重。
   - `db.insert_doc(conn, row)`。
6. 写入 `source_runs`。
7. 返回结果，不因单源异常中断循环。

超时说明：Python 线程无法安全强杀。runner 超时只保证主循环不被阻塞，采集器内部的 httpx timeout 必须更短。文档中明确该限制。

优先级与到期：

```python
due_at = previous.last_started_at + collector.min_interval
if now >= due_at:
    run
```

排序：

```python
sorted(collectors, key=lambda c: (c.priority, c.source_name))
```

默认优先级：

| 采集器 | priority | min_interval |
| --- | --- | --- |
| `baidu_hot` | 10 | 300 |
| `weibo_hot` | 10 | 300 |
| `rss` | 20 | 300 |

连续失败冷却：

- `consecutive_failures >= CHRONICLE_COLLECTOR_MAX_CONSECUTIVE_FAILURES` 时，`now - last_finished_at < CHRONICLE_COLLECTOR_FAILURE_COOLDOWN` 则跳过。
- `blocked` 不计入网络失败，但保持 `blocked` 状态。
- `partial` 视为成功，重置连续失败。
- 跳过期间不覆盖最后一次状态，避免 `/sources` 把错误隐藏成 `skipped`。

状态判定：

| 条件 | status |
| --- | --- |
| 采集器被 robots 禁止 | `blocked` |
| 抛异常或超时 | `error` |
| 有文档且有 warnings | `partial` |
| 有文档无 warnings | `ok` |
| 无文档无 warnings | `ok`（空榜单是正常情况） |
| 未配置或未启用 | `skipped`，仅在首次可见性需要时写入 |

### 5.5 RSS 采集器

文件：`collectors/rss.py`

配置：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `CHRONICLE_RSS_ENABLED` | `true` | 总开关 |
| `CHRONICLE_RSS_FEEDS` | `[]` | JSON 数组，http/https URL |
| `CHRONICLE_RSS_TIMEOUT` | `15` | 单次 HTTP 超时秒 |
| `CHRONICLE_RSS_MAX_RETRIES` | `2` | 429/5xx/超时重试次数 |
| `CHRONICLE_RSS_MAX_ITEMS_PER_FEED` | `20` | 每 feed 最多条数 |
| `CHRONICLE_RSS_FETCH_FULLTEXT` | `true` | 是否抓取原文正文 |
| `CHRONICLE_RSS_FULLTEXT_TIMEOUT` | `10` | 单篇正文超时 |
| `CHRONICLE_RSS_MAX_CONTENT_CHARS` | `20000` | 正文截断 |
| `CHRONICLE_RSS_MIN_INTERVAL` | `300` | 最小采集间隔 |
| `CHRONICLE_RSS_USER_AGENT` | `EventTimelineEngine/0.1 (+https://github.com/<owner>/event-timeline-engine)` | 请求 UA |

解析流程：

1. 对每个 feed URL 独立执行 `_fetch_feed()`。
2. `httpx.Client(headers={"User-Agent": ...}, follow_redirects=True, timeout=...)`。
3. 非 2xx：
   - 429、5xx、超时、连接错误按指数退避重试，最多 `max_retries`。
   - 其余 4xx 直接失败，不重试。
4. `feedparser.parse(response.content)`。
5. `bozo` 为真时记录 warning，但若 entries 非空仍继续。
6. 每个 entry：
   - 标题：`entry.title`，去空白与 HTML 标签。
   - 链接：`entry.link`，校验 http/https。
   - 正文：`entry.content[0].value` 或 `entry.summary`，BeautifulSoup 去标签。
   - 时间：`published_parsed` 或 `updated_parsed`，转 UTC。
   - 来源：`rss:<feed host>`。
   - `external_id`：`entry.id`/`entry.guid` 优先，否则规范化 URL 哈希。
   - `raw_meta`：feed_url、feed_title、entry_id、published_raw。
7. 若正文长度小于阈值且 `fetch_fulltext=true`，尝试用 readability 抓原文；失败则保留摘要并 warning。
8. 单 feed 异常只记录 warning，不抛出；所有 feed 都失败时抛 `CollectorError`。
9. 批次内按 `(source, external_id)` 去重。
10. 截断每 feed 条数与正文长度。

失败隔离测试：

```python
def test_one_feed_failure_does_not_block_others(client, settings):
    ...
```

测试使用 `httpx.MockTransport` 返回 500/200，不依赖网络。

### 5.6 中文热搜采集器

#### 5.6.1 选择结论

默认实现百度热搜，原因：

1. 2026-11-12 只读探测返回 200 JSON，无需登录或 Cookie。
2. `top.baidu.com/robots.txt` 返回 404，未声明禁止。
3. 榜单页自述每 5 分钟更新，适合作为低频热点源。
4. 微博公开接口返回 403 且 robots 对通用 UA 禁止；知乎接口返回 401 且 robots 禁止。两者都不适合作为默认 P0 源。

该结论是运行时观察，不是永久保证。采集器必须做 robots 检查、限频和失败降级。

#### 5.6.2 百度热搜

文件：`collectors/baidu.py`

接口：

```text
GET https://top.baidu.com/api/board?platform=wise&tab=realtime
```

响应结构不稳定，因此不写死固定下标。解析器递归遍历 JSON，收集同时包含 `word` 字段的 dict：

```python
def _iter_items(value):
    if isinstance(value, dict):
        if isinstance(value.get("word"), str) and value["word"].strip():
            yield value
        for child in value.values():
            yield from _iter_items(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_items(child)
```

字段映射：

| 榜单字段 | RawDocument |
| --- | --- |
| `word` | `title` |
| `url` | `url`，缺失时用 `https://www.baidu.com/s?wd=<quote(word)>` |
| `index` / 顺序 | `raw_meta.rank` |
| `hotTag` | `raw_meta.hot_tag` |
| `labelTagName` / `newHotName` | `raw_meta.label` |
| 采集时间 | `published_at` |

`content` 由标题、排名、标签组成，例如：

```text
<word>。百度热搜第 3 名，标签：热。
```

`external_id`：

```python
date_bucket = datetime.now(timezone.utc).strftime("%Y-%m-%d")
external_id = "baidu-" + sha256(f"{word}\n{date_bucket}".encode()).hexdigest()[:20]
```

同一天同一词条保持稳定，跨天视为新的榜单快照。`source="baidu_hot"`。

限频与合规：

- `min_interval=300` 秒。
- UA 使用项目标识，不伪装浏览器。
- 每次运行前用 `urllib.robotparser.RobotFileParser` 检查 `https://top.baidu.com/robots.txt` 对目标路径的许可。
- robots 结果为禁止时抛 `RobotsDeniedError`，runner 记录 `blocked`，不重试。
- robots 获取失败时按“未知”处理：记录 warning，仍按项目默认策略请求一次；不无限重试。该策略需要在 `docs/compliance.md` 说明。
- 请求超时 15 秒，重试 2 次，仅对 429/5xx/网络错误。
- 不发送 Cookie、Authorization、Referer 伪造。
- 只保存公开榜单字段，不保存用户信息。

测试：

- fixture JSON 包含正常条目、缺失 URL、空 word、非 dict 节点。
- 解析条数不超过 limit。
- 429 抛 `CollectorError`。
- robots 禁止时不发请求（mock client 断言未调用）。
- 限频：连续两次调用第二次不请求。

#### 5.6.3 微博热搜（实验性，P1）

文件：`collectors/weibo.py`

- 默认 `CHRONICLE_WEIBO_HOT_ENABLED=false`。
- 目标接口 `https://weibo.com/ajax/side/hotSearch`。
- 与百度相同的 robots 检查与限频。
- 当前 robots 对通用 UA 禁止，因此默认配置下预期状态为 `blocked`，不产生文档。
- 保留解析器与 fixture，便于未来官方 API 或授权数据源替换。
- 不实现 Cookie 登录、验证码绕过、浏览器自动化。

该适配器不计入 DoD-2。DoD-2 使用百度热搜。

### 5.7 采集器扩展指南

新增平台只需：

1. 在 `collectors/` 新建模块，继承 `BaseCollector`。
2. 设置 `source_name`、`kind`、`priority`、`min_interval`。
3. 实现 `fetch()`，返回 `list[RawDocument]`。
4. 在 `collectors/registry.py` 注册，增加配置开关。
5. 添加 fixture 与 mock 测试。
6. 在 `docs/collector-guide.md` 增加说明。

不需要修改 `chronicle/cluster/*`、`chronicle/storage/db.py` 或 API 查询逻辑。

---

## 6. 存储设计

### 6.1 现有 schema v3

```sql
CREATE TABLE docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT,
    external_id TEXT,
    title TEXT,
    url TEXT,
    text TEXT,
    ts INTEGER
);

CREATE TABLE vectors (
    doc_id INTEGER PRIMARY KEY,
    dim INTEGER,
    vec BLOB,
    FOREIGN KEY(doc_id) REFERENCES docs(id) ON DELETE CASCADE
);

CREATE TABLE clusters (
    doc_id INTEGER PRIMARY KEY,
    cluster_id TEXT,
    score REAL,
    ts INTEGER,
    FOREIGN KEY(doc_id) REFERENCES docs(id) ON DELETE CASCADE
);
```

索引：`docs(ts)`、`docs(source)`、`clusters(cluster_id)`、`clusters(ts)`、`unique(docs.source, docs.external_id)`、`unique(clusters.doc_id)`。

### 6.2 schema v4

新增：

```sql
ALTER TABLE docs ADD COLUMN raw_meta TEXT;

CREATE TABLE IF NOT EXISTS source_runs (
    source TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (
        status IN ('ok', 'partial', 'error', 'blocked', 'skipped')
    ),
    last_started_at INTEGER,
    last_finished_at INTEGER,
    last_success_at INTEGER,
    docs_fetched INTEGER NOT NULL DEFAULT 0,
    docs_stored INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER,
    warnings TEXT,
    error TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0
);
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `source` | collector 的 `source_name`，例如 `rss`、`baidu_hot` |
| `status` | 最近一次运行状态 |
| `last_started_at` | 本次开始时间，UTC 秒 |
| `last_finished_at` | 本次结束时间，UTC 秒 |
| `last_success_at` | 最近一次 `ok` 或 `partial` 时间 |
| `docs_fetched` | 采集器返回的文档数 |
| `docs_stored` | 实际 upsert 的文档数 |
| `duration_ms` | 耗时 |
| `warnings` | JSON 数组文本，单条截断 |
| `error` | 错误摘要，截断 500 字符 |
| `consecutive_failures` | 连续网络失败次数 |

### 6.3 迁移实现

```python
SCHEMA_VERSION = 4


def _migrate_to_v4(conn: sqlite3.Connection) -> None:
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(docs)").fetchall()
    }
    if "raw_meta" not in columns:
        conn.execute("ALTER TABLE docs ADD COLUMN raw_meta TEXT")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS source_runs ("
        "source TEXT PRIMARY KEY,"
        "status TEXT NOT NULL CHECK (status IN "
        "('ok','partial','error','blocked','skipped')),"
        "last_started_at INTEGER,"
        "last_finished_at INTEGER,"
        "last_success_at INTEGER,"
        "docs_fetched INTEGER NOT NULL DEFAULT 0,"
        "docs_stored INTEGER NOT NULL DEFAULT 0,"
        "duration_ms INTEGER,"
        "warnings TEXT,"
        "error TEXT,"
        "consecutive_failures INTEGER NOT NULL DEFAULT 0"
        ")"
    )
```

`_ensure_schema` 在 `user_version < 4` 时调用，仍与版本号写入共享事务。迁移失败整体回滚。

### 6.4 `insert_doc` 变更

```python
def insert_doc(conn, doc):
    meta = doc.get("raw_meta")
    raw_meta = json.dumps(meta, ensure_ascii=False) if meta is not None else None
    ...
    INSERT INTO docs(source, external_id, title, url, text, ts, raw_meta)
    VALUES(?,?,?,?,?,?,?)
    ON CONFLICT(source, external_id) DO UPDATE SET
        title=excluded.title,
        url=excluded.url,
        text=excluded.text,
        ts=excluded.ts,
        raw_meta=excluded.raw_meta
```

派生数据失效规则保持不变：只有 `title` 或 `text` 变化时才删除 `vectors` 与 `clusters`。`raw_meta`、`url`、`ts` 变化不触发失效，避免热搜排名变化导致重复聚类。

### 6.5 `source_runs` 方法

```python
def upsert_source_run(conn, run: dict) -> None: ...
def get_source_runs(conn) -> dict[str, dict]: ...
def get_source_run(conn, source: str) -> dict | None: ...
```

`upsert_source_run` 使用 `ON CONFLICT(source) DO UPDATE`。`warnings` 以 JSON 数组存储，读取时解析；解析失败返回空列表并记录日志。

### 6.6 读写并发

- 继续使用 WAL、`busy_timeout=30`、`foreign_keys=ON`。
- 所有写操作短事务，不在事务内做 HTTP 或模型推理。
- Compose 增加 `init` 一次性服务，先完成迁移，其他服务 `depends_on` 它。
- 采集器与调度器可能同时写 SQLite，WAL 允许一个写者，busy timeout 缓解锁冲突。当前规模可接受，未来再考虑 PostgreSQL。
- `source_runs` 只有采集器写，API 只读，冲突概率低。

### 6.7 已知限制

- 无自动数据保留策略，`docs` 会持续增长。
- 聚类只处理最近 `CHRONICLE_CLUSTER_BATCH_SIZE` 篇，较老文档可能失去 assignments。
- 事件 ID 依赖成员文档 ID，成员变化会生成新 ID。
- 这些问题在本期文档中说明，不在 MVP 中重构。

---

## 7. 去重、聚类与时间线接入

### 7.1 现有流程

```text
get_recent_docs(limit=batch_size)
  -> titles
  -> deduplicate(titles) 返回每个标题的代表下标
  -> 只保留代表文档
  -> encode(title + text)
  -> cluster_embeddings(X, min_cluster_size)
  -> 每个簇生成 ev-<sha256(doc_ids)>
  -> replace_assignments(所有输入文档, assignments)
```

问题：重复文档被排除在 `filtered` 之外，`replace_assignments` 又会清空它们的旧 assignments，因此近重复的多源报道不会出现在任何时间线。

### 7.2 目标流程

```python
rep = deduplicate(titles, threshold=..., num_perm=...)

members: dict[int, list[int]] = {}
for index, representative in enumerate(rep):
    members.setdefault(representative, []).append(index)

representative_indices = sorted(members)
filtered = [docs[i] for i in representative_indices]
position = {original: pos for pos, original in enumerate(representative_indices)}

X = encode([... filtered ...])
labels, probs = cluster_embeddings(X, min_cluster_size=...)

clusters: dict[int, list[int]] = {}
for pos, label in enumerate(labels):
    if label != -1:
        clusters.setdefault(int(label), []).append(pos)

assignments: list[tuple[int, str, float]] = []
for positions in clusters.values():
    representative_doc_ids = [int(filtered[pos]["id"]) for pos in positions]
    cluster_id = _cluster_id(representative_doc_ids)
    for pos in positions:
        original = representative_indices[pos]
        for duplicate_index in members[original]:
            assignments.append(
                (int(docs[duplicate_index]["id"]), cluster_id, float(probs[pos]))
            )

db.replace_assignments(
    conn, [int(doc["id"]) for doc in docs], assignments
)
```

效果：

1. 只有代表文档参与嵌入与聚类，计算量与基线一致。
2. 重复文档获得代表文档的 `cluster_id` 与 `score`，保留在时间线。
3. 事件 ID 只由代表文档 ID 生成，语义与基线一致。
4. 代表文档被判定为噪声时，其重复文档也不分配，保持一致性。
5. 原有“批次结束后清理噪声 assignments”的行为不变。

### 7.3 中文文本适配

基线问题：

- `minhash_signature` 使用 `text.lower().split()`。中文没有空格时，整句被当作一个 token，任意两句话的 Jaccard 近似为 0。
- TF-IDF 使用 `token_pattern=r"(?u)\b\w+\b"`。中文长句同样会被当作少量 token，语义区分度差。

最小适配：

```python
_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def is_cjk_heavy(text: str) -> bool:
    chars = [char for char in text if not char.isspace()]
    if not chars:
        return False
    cjk = sum(1 for char in chars if _CJK_RE.match(char))
    return cjk / len(chars) >= 0.2


def tokenize_for_minhash(text: str) -> list[str]:
    lowered = text.lower()
    if not is_cjk_heavy(lowered):
        return lowered.split()
    chars = [char for char in lowered if not char.isspace()]
    if len(chars) <= 3:
        return chars
    return ["".join(chars[index : index + 3]) for index in range(len(chars) - 2)]
```

TF-IDF：

```python
if any(is_cjk_heavy(text) for text in safe_texts):
    vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 4),
        max_features=8192,
        norm="l2",
    )
else:
    vectorizer = TfidfVectorizer(
        max_features=4096,
        ngram_range=(1, 2),
        norm="l2",
        token_pattern=r"(?u)\b\w+\b",
    )
```

边界：

- 不替换 MinHash 或 HDBSCAN 算法，只改变 token/特征提取。
- 纯英文行为保持不变，原有测试必须通过。
- 中文短文本（1 到 3 字）降级为字符集合，仍可计算。
- 空文本、标点文本沿用现有空向量处理。
- 语义模式默认模型仍是上游 `all-MiniLM-L6-v2`。中文为主的部署可在 `.env` 设置 `CHRONICLE_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`，并安装 `[embeddings]`。不强制下载。

### 7.4 多源 fixture 设计

事件主题：虚构公司 Acme 发布 X1 设备。

| 来源 | 标题 | 正文 |
| --- | --- | --- |
| `rss:a.example` | Acme launches X1 device | Acme announced the X1 device, a new battery powered sensor. |
| `rss:b.example` | Acme X1 sensor goes on sale | The X1 sensor from Acme is available, with a new battery and sensor. |
| `baidu_hot` | Acme X1 发布 | Acme X1 发布。百度热搜第 5 名。 |

测试步骤：

1. 使用临时数据库。
2. 插入上述 3 篇文档，`source` 分别为两个 RSS 主机与 `baidu_hot`。
3. 设置 `embedding_backend=tfidf`、`cluster_min_size=2`、`dedup_threshold=0.85`。
4. 调用 `pipeline.run_batch()`。
5. 断言：
   - 至少一个 cluster 包含 3 篇文档。
   - `sources` 至少包含 2 个不同来源。
   - `/events/{id}/timeline` 返回 3 篇且 `ts` 升序。
6. 另设一个近重复标题测试，断言重复文档被映射到同一 cluster，而不是消失。

不依赖实时网络，不下载模型。

### 7.5 回归保护

必须保持通过的现有测试：

- `test_dedup_high_threshold_and_short_signatures`
- `test_empty_titles_not_collapsed`
- `test_event_identity_independent_of_document_order`
- `test_batch_clears_noise_assignments`
- `test_offline_demo_creates_three_events`
- `test_search_timeline_and_stats`
- `test_legacy_schema_upgrade_preserves_newest_document`
- `test_migration_rolls_back_on_failure`
- `test_tfidf_handles_sparse_vocabulary`
- 所有 API 与 DB 测试

新增测试不得通过放宽原有断言来“通过”。

---

## 8. API 设计

### 8.1 端点

| 方法 | 路径 | 说明 | 变更 |
| --- | --- | --- | --- |
| GET | `/` | API 元信息 | 保留 |
| GET | `/health` | 存活与数据库状态 | 增强 |
| GET | `/ready` | 数据库就绪，失败 503 | 保留 |
| GET | `/sources` | 采集器与最近状态 | 新增 |
| GET | `/events` | 事件列表 | 保留，增量字段 |
| GET | `/events/{id}` | 事件详情 | 保留，增量 `raw_meta` |
| GET | `/events/{id}/timeline` | 时间线升序 | 保留 |
| GET | `/stats` | 语料统计 | 保留 |
| GET | `/docs` | OpenAPI | 保留 |

### 8.2 `/health`

响应：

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

数据库不可用：

```json
{
  "ok": false,
  "status": "degraded",
  "version": "0.1.0",
  "database": {
    "ok": false,
    "schema_version": null
  }
}
```

HTTP 状态码保持 200，供存活探针区分“进程活着但数据库坏了”。`/ready` 在数据库不可用时返回 503。错误日志不包含数据库绝对路径。

### 8.3 `/sources`

响应：

```json
{
  "collectors": [
    {
      "name": "baidu_hot",
      "kind": "hot",
      "priority": 10,
      "enabled": true,
      "experimental": false,
      "health": true,
      "last_run": {
        "status": "ok",
        "started_at": 1762950000,
        "finished_at": 1762950002,
        "last_success_at": 1762950002,
        "docs_fetched": 30,
        "docs_stored": 30,
        "duration_ms": 2100,
        "warnings": [],
        "error": null,
        "consecutive_failures": 0
      }
    },
    {
      "name": "rss",
      "kind": "rss",
      "priority": 20,
      "enabled": true,
      "experimental": false,
      "health": true,
      "last_run": null
    }
  ]
}
```

要求：

- 构建 registry 不发起网络请求，使用 `build_all()`，因此未启用的采集器也会显示。
- `health_check()` 只检查配置。
- `last_run` 来自 `source_runs`，无记录时为 `null`。
- 不返回 feed URL 的查询参数、Cookie 或密钥。

### 8.4 `/events`

保留现有参数：

- `limit`、`offset`、`min_docs`、`sort_by=size|score|latest`、`q`、`source`、`since`、`until`。

`score` 即聚类置信度。README 说明 `sort_by=score` 对应“按置信度排序”。

响应字段保持不变，新增字段只做增量：

```json
[
  {
    "cluster_id": "ev-abc123",
    "n_docs": 3,
    "score": 0.91,
    "summary": "Acme announced the X1 device.",
    "sample": [
      {"title": "Acme launches X1 device", "url": "https://a.example/x1"}
    ],
    "first_seen": 1762940000,
    "last_seen": 1762950000,
    "sources": ["baidu_hot", "rss:a.example", "rss:b.example"]
  }
]
```

### 8.5 `/events/{id}/timeline`

响应：

```json
{
  "cluster_id": "ev-abc123",
  "summary": "Acme announced the X1 device.",
  "docs": [
    {
      "id": 1,
      "source": "rss:a.example",
      "title": "Acme launches X1 device",
      "url": "https://a.example/x1",
      "text": "Acme announced the X1 device.",
      "ts": 1762940000,
      "score": 0.91,
      "raw_meta": {
        "feed_title": "A Example",
        "collector": "rss",
        "fetched_at": 1762940100
      }
    }
  ]
}
```

排序：`(ts, id)` 升序。`EventDoc.raw_meta` 为可选字段，解析失败时为 `null`。

### 8.6 错误语义

| 场景 | 状态码 | 响应 |
| --- | --- | --- |
| 事件不存在 | 404 | `{"detail": "Cluster not found"}` |
| `since > until` | 422 | `{"detail": "since must be at most until"}` |
| 数据库不可用（`/ready`） | 503 | `{"detail": "Database unavailable"}` |
| 未处理异常 | 500 | `{"detail": "Internal server error"}`，日志含堆栈，响应不含 |
| 采集器不可用 | 200（`/sources` 内状态 `error`） | 不把采集失败映射成 API 5xx |

---

## 9. 配置设计

### 9.1 配置原则

- 全部使用 `CHRONICLE_` 前缀，沿用 Pydantic Settings。
- 新增配置有默认值，除 `.env.example` 外不需要额外文件。
- 列表使用 JSON 数组，避免逗号与 URL 查询参数冲突。
- 密钥只从环境变量读取，默认空，不写入日志。
- 配置在进程启动时读取；修改后重启服务生效。

### 9.2 新增配置

| 变量 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `CHRONICLE_COLLECTOR_RUN_TIMEOUT` | int | `120` | 单采集器 runner 级超时秒 |
| `CHRONICLE_RSS_ENABLED` | bool | `true` | RSS 总开关 |
| `CHRONICLE_RSS_FEEDS` | list[str] | `[]` | RSS/Atom URL 列表，JSON |
| `CHRONICLE_RSS_TIMEOUT` | int | `15` | 单 feed 超时 |
| `CHRONICLE_RSS_MAX_RETRIES` | int | `2` | 重试次数 |
| `CHRONICLE_RSS_MAX_ITEMS_PER_FEED` | int | `20` | 每 feed 条数上限 |
| `CHRONICLE_RSS_FETCH_FULLTEXT` | bool | `true` | 是否抓正文 |
| `CHRONICLE_RSS_FULLTEXT_TIMEOUT` | int | `10` | 单篇正文超时 |
| `CHRONICLE_RSS_FULLTEXT_MIN_CHARS` | int | `500` | 低于该长度才抓全文 |
| `CHRONICLE_RSS_MAX_CONTENT_CHARS` | int | `20000` | 正文截断 |
| `CHRONICLE_RSS_MIN_INTERVAL` | int | `300` | 最小采集间隔 |
| `CHRONICLE_RSS_USER_AGENT` | str | 项目 UA | 请求 UA |
| `CHRONICLE_HOT_USER_AGENT` | str | 项目 UA | 热搜请求 UA |
| `CHRONICLE_BAIDU_HOT_ENABLED` | bool | `true` | 百度热搜开关 |
| `CHRONICLE_BAIDU_HOT_LIMIT` | int | `30` | 榜单条数 |
| `CHRONICLE_BAIDU_HOT_TIMEOUT` | int | `15` | 请求超时 |
| `CHRONICLE_BAIDU_HOT_MAX_RETRIES` | int | `2` | 重试次数 |
| `CHRONICLE_BAIDU_HOT_MIN_INTERVAL` | int | `300` | 最小采集间隔 |
| `CHRONICLE_WEIBO_HOT_ENABLED` | bool | `false` | 微博实验性开关 |
| `CHRONICLE_WEIBO_HOT_LIMIT` | int | `30` | 微博条数 |
| `CHRONICLE_WEIBO_HOT_TIMEOUT` | int | `15` | 请求超时 |
| `CHRONICLE_WEIBO_HOT_MAX_RETRIES` | int | `2` | 重试次数 |
| `CHRONICLE_WEIBO_HOT_MIN_INTERVAL` | int | `300` | 最小间隔 |
| `CHRONICLE_LLM_ENABLED` | bool | `false` | LLM 摘要开关 |
| `CHRONICLE_LLM_BASE_URL` | str | `https://api.openai.com/v1` | OpenAI 兼容端点 |
| `CHRONICLE_LLM_MODEL` | str | `gpt-4o-mini` | 模型名 |
| `CHRONICLE_LLM_API_KEY` | str | 空 | 仅环境变量 |
| `CHRONICLE_LLM_TIMEOUT` | int | `20` | 请求超时 |
| `CHRONICLE_LLM_MAX_INPUT_CHARS` | int | `12000` | 输入截断 |

保留原有配置：`CHRONICLE_DB_PATH`、`CHRONICLE_CLUSTER_*`、`CHRONICLE_DEDUP_*`、`CHRONICLE_EMBEDDING_*`、`CHRONICLE_SUMMARY_*`、`CHRONICLE_LOG_*`。

### 9.3 `.env.example` 示例

```dotenv
# Database
CHRONICLE_DB_PATH=data/chronicle.db

# RSS: at least two feeds for the quick start
CHRONICLE_RSS_ENABLED=true
CHRONICLE_RSS_FEEDS=["https://www.36kr.com/feed","https://sspai.com/feed"]
CHRONICLE_RSS_MAX_ITEMS_PER_FEED=20
CHRONICLE_RSS_FETCH_FULLTEXT=true
CHRONICLE_RSS_MIN_INTERVAL=300

# Chinese hot search
CHRONICLE_BAIDU_HOT_ENABLED=true
CHRONICLE_BAIDU_HOT_LIMIT=30
CHRONICLE_BAIDU_HOT_MIN_INTERVAL=300

# Experimental, disabled by default
CHRONICLE_WEIBO_HOT_ENABLED=false

# Clustering
CHRONICLE_CLUSTER_SCHEDULE=300
CHRONICLE_CLUSTER_MIN_SIZE=3
CHRONICLE_CLUSTER_BATCH_SIZE=400
CHRONICLE_DEDUP_THRESHOLD=0.85
CHRONICLE_EMBEDDING_BACKEND=tfidf

# Optional LLM summary
CHRONICLE_LLM_ENABLED=false
CHRONICLE_LLM_BASE_URL=https://api.openai.com/v1
CHRONICLE_LLM_MODEL=gpt-4o-mini
CHRONICLE_LLM_API_KEY=
```

说明：

- `CHRONICLE_EMBEDDING_BACKEND=tfidf` 让快速开始不需要下载模型。需要语义模式时改为 `auto` 或 `semantic` 并安装 `[embeddings]`。
- 示例 RSS 仅用于演示，实际可用性取决于网络与站点策略，README 提醒用户替换。
- `.env` 必须在 `.gitignore` 中。

---

## 10. 摘要与 LLM 设计

### 10.1 抽取式摘要

保留 `summarize(docs, max_sentences)`。默认路径不变，API 在 LLM 关闭时使用它。

### 10.2 LLM 摘要

新增：

```python
def summarize_event(
    docs: list[dict],
    max_sentences: int = 3,
    client: httpx.Client | None = None,
) -> str:
    extractive = summarize(docs, max_sentences=max_sentences)
    if not settings.llm_enabled or not settings.llm_api_key:
        return extractive
    try:
        return _summarize_with_llm(docs, max_sentences, client=client)
    except Exception as exc:
        logger.warning("LLM summary failed; falling back: %s", type(exc).__name__)
        return extractive
```

`_summarize_with_llm`：

- 使用 `httpx.post` 到 `{base_url}/chat/completions`。测试可传入带 `MockTransport` 的 `httpx.Client`。
- 请求头 `Authorization: Bearer <key>`，不记录头。
- 输入文档按时间排序，截断到 `llm_max_input_chars`。
- 提示词要求“只使用给定材料，输出不超过 N 句，不编造”。
- 解析 `choices[0].message.content`。
- 空结果视为失败，回退抽取式。
- 超时、401、429、5xx、JSON 解析失败均回退。

测试使用 `httpx.MockTransport`：

- 成功返回。
- 401。
- 500。
- 超时。
- 无密钥。
- 开关关闭。
- 断言日志不含密钥。

### 10.3 安全

- `CHRONICLE_LLM_API_KEY` 只从环境读取。
- `.env.example` 值为空。
- CI 密钥扫描覆盖 `sk-`、`ghp_`、`AKIA`、私钥头。
- 错误日志只记录异常类型与状态码，不记录请求头。
- LLM 默认关闭，CI 不配置密钥。

---

## 11. Docker 与部署

### 11.1 Dockerfile

多阶段构建：

```dockerfile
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
```

说明：

- 默认不安装 `[embeddings]`，镜像不包含模型。
- 构建阶段需要编译工具，运行阶段不保留。
- 运行阶段只复制 venv，不复制源码与测试。
- 非 root 用户 `etl`。
- 不在 Dockerfile 中声明全局 `HEALTHCHECK`。该镜像同时运行 API、collector、scheduler，全局 HTTP 探针会把后两者误判为不健康。API 健康检查放在 Compose 的 `api.healthcheck`，使用标准库，不额外安装 curl。

### 11.2 docker-compose.yml

```yaml
services:
  init:
    build: .
    command:
      - python
      - -c
      - |
        from chronicle.storage import db
        db.connect().close()
    env_file:
      - path: .env
        required: false
    volumes:
      - chronicle-data:/app/data
    restart: "no"

  api:
    build: .
    command: chronicle-api
    depends_on:
      init:
        condition: service_completed_successfully
    ports:
      - "127.0.0.1:8000:8000"
    env_file:
      - path: .env
        required: false
    volumes:
      - chronicle-data:/app/data
    restart: unless-stopped
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
      interval: 30s
      timeout: 5s
      retries: 3

  collector:
    build: .
    command: chronicle-collector
    depends_on:
      init:
        condition: service_completed_successfully
    env_file:
      - path: .env
        required: false
    volumes:
      - chronicle-data:/app/data
    restart: unless-stopped

  scheduler:
    build: .
    command: chronicle-scheduler
    depends_on:
      init:
        condition: service_completed_successfully
    env_file:
      - path: .env
        required: false
    volumes:
      - chronicle-data:/app/data
    restart: unless-stopped

volumes:
  chronicle-data:
```

要求：

- Docker Compose 版本支持 `env_file.required`（2.24+）。README 注明最低版本。
- 如果用户使用旧版 Compose，先 `cp .env.example .env`，再把 `required: false` 改为普通 `env_file: .env`。
- API 默认只绑定 `127.0.0.1`，避免无鉴权 API 暴露公网。
- `init` 失败时其他服务不启动，避免并发迁移。
- `depends_on` 只控制启动顺序，不保证采集器健康；这是可接受的 MVP 语义。

### 11.3 本地开发

```bash
python -m pip install -e ".[dev]"
cp .env.example .env
chronicle-api
chronicle-collector
chronicle-scheduler
```

Windows PowerShell：

```powershell
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
chronicle-api
```

### 11.4 升级与迁移

- 启动时自动执行 schema v4 迁移，事务失败会回滚。
- 升级前建议备份 SQLite 文件。
- 旧数据库 `docs` 表新增 `raw_meta` 列，历史值为 NULL。
- `source_runs` 初始为空，第一次采集后填充。
- 不支持 schema 版本高于当前代码的数据库，沿用基线的 `RuntimeError` 行为。

---

## 12. 测试策略

### 12.1 测试金字塔

| 层级 | 范围 | 工具 |
| --- | --- | --- |
| 单元 | URL 规范化、RawDocument 校验、RSS 解析、百度解析、robots、限频、CJK token | pytest，fixture，monkeypatch |
| 集成 | runner 失败隔离、优先级、状态持久化、schema 迁移 | pytest + 临时 SQLite |
| 流水线 | 多源 fixture 去重、重复映射、聚类、时间线 | pytest + TF-IDF，无模型下载 |
| API | `/health`、`/ready`、`/sources`、`/events`、`/timeline` | FastAPI TestClient |
| 契约 | 响应字段与顺序 | Pydantic + 断言 |
| 实时 | 真实 RSS/百度请求 | `@pytest.mark.live`，默认跳过 |
| 部署 | Docker 构建、Compose 启动、`/health` | CI |

### 12.2 关键 fixture

| 文件 | 用途 |
| --- | --- |
| `rss_rss2.xml` | RSS 2.0，两个 entry，含 guid、pubDate、description |
| `rss_atom.xml` | Atom，含 id、updated、content |
| `baidu_hot.json` | 正常条目、缺失 URL、空 word、嵌套节点、异常条目 |
| `weibo_hot.json` | 微博实验性解析 |
| `multisource_docs.json` | 两个 RSS 与一个热搜的同一事件 |
| `near_duplicate_docs.json` | 近重复标题，验证映射 |

fixture 不包含真实个人信息、Cookie 或密钥。RSS 内容为虚构示例。

### 12.3 测试用例清单

采集器基础：

- `RawDocument` 拒绝非 http/https URL。
- `published_at` 无时区时按 UTC 处理。
- `external_id` 缺省时由规范化 URL 派生。
- URL 去除 `utm_*`、`fbclid`、片段、末尾斜杠。
- registry 重复注册报错。
- registry 按 priority 排序。

RSS：

- 解析 RSS 2.0 与 Atom。
- 单 feed 500，另一个 feed 正常，仍返回正常文档。
- 429 重试后成功，断言调用次数。
- 4xx 不重试。
- 超时降级为 warning。
- 全文抓取开关关闭时不发第二请求。
- 正文超过上限时截断。
- 空 feed 返回空列表，不抛异常。

百度热搜：

- 解析正常 fixture，数量不超过 limit。
- 缺失 URL 时生成搜索 URL。
- 空 word 跳过。
- 429 抛 `CollectorError`。
- robots 禁止时不调用 HTTP client。
- 限频：第二次调用不请求。
- 非 JSON 响应降级。

Runner：

- 热点源先于 RSS 执行。
- 未到 `min_interval` 的采集器被跳过。
- 单采集器异常不阻塞后续采集器。
- 采集成功写入 `source_runs`，状态为 `ok`。
- 部分 feed 失败时 `docs>0` 且状态为 `partial`。
- 全部失败时状态为 `error`，`consecutive_failures` 增加。
- 连续失败达到阈值后进入冷却。
- 同一批次重复 `(source, external_id)` 只入库一次。

流水线：

- 多源 fixture 形成至少一个包含 2 个以上来源的簇。
- 近重复文档映射到代表文档的簇，时间线包含全部文档。
- 中文近义标题可被 CJK token 化处理，不因整句单 token 退化。
- 原有噪声、空输入、零向量、最小簇测试保持通过。
- 事件 ID 与文档顺序无关。

数据库：

- schema v3 升级到 v4 后 `raw_meta` 与 `source_runs` 存在。
- 迁移失败回滚。
- `insert_doc` 写入并解析 `raw_meta`。
- `source_runs` upsert 与读取。
- 旧数据库数据保留。

API：

- `/health` 正常与数据库故障两种响应。
- `/ready` 数据库故障 503。
- `/sources` 无记录时 `last_run=null`。
- `/sources` 返回状态、计数、warnings。
- `/events` 排序、过滤、分页不回退。
- `/timeline` 升序与 404。
- 响应不包含数据库路径或密钥。

LLM：

- 开关关闭不请求。
- 无密钥回退。
- 成功、401、500、超时、空响应均回退。
- 日志不包含密钥。

### 12.4 命令

```bash
python -m pip install -e ".[dev]"
ruff check chronicle apps collectors tests
black --check chronicle apps collectors tests
mypy chronicle apps collectors
pytest -q
pytest -q -m live  # 可选，真实网络
```

覆盖率：

```bash
pytest --cov=chronicle --cov=apps --cov=collectors --cov-report=term-missing
```

目标：新增 `collectors/` 与 runner 行覆盖率不低于 85%；整体不因新增代码明显下降。MVP 不设硬性覆盖率门禁，报告实际数字。

### 12.5 实时测试边界

- `@pytest.mark.live` 注册在 `pyproject.toml` 的 markers 中，避免 `--strict-markers` 报错。
- 默认 `pytest` 不运行 live。
- live 测试失败不影响 CI。
- 实时测试只验证 200 与基本字段，不写入生产数据库。
- 不在 CI 中请求第三方站点，避免不稳定与合规争议。

---

## 13. CI/CD

### 13.1 Workflow

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

permissions:
  contents: read

env:
  CHRONICLE_EMBEDDING_BACKEND: tfidf

jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
          cache: pip
      - run: python -m pip install -e ".[dev]"
      - run: ruff check chronicle apps collectors tests
      - run: black --check chronicle apps collectors tests
      - run: mypy chronicle apps collectors

  test:
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        include:
          - os: ubuntu-latest
            python-version: "3.11"
          - os: ubuntu-latest
            python-version: "3.12"
          - os: ubuntu-latest
            python-version: "3.13"
          - os: windows-latest
            python-version: "3.12"
          - os: macos-latest
            python-version: "3.12"
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
      - run: python -m pip install -e ".[dev]"
      - run: pytest -q --cov=chronicle --cov=apps --cov=collectors --cov-report=xml
      - run: chronicle --version
      - run: chronicle demo --db demo.db
      - uses: actions/upload-artifact@v7
        if: matrix.os == 'ubuntu-latest' && matrix.python-version == '3.12'
        with:
          name: coverage
          path: coverage.xml

  docker:
    runs-on: ubuntu-latest
    needs: [quality]
    steps:
      - uses: actions/checkout@v7
      - run: docker build -t event-timeline-engine:ci .
      - run: docker compose config
      - name: Start API with collectors disabled
        env:
          CHRONICLE_RSS_ENABLED: "false"
          CHRONICLE_BAIDU_HOT_ENABLED: "false"
          CHRONICLE_WEIBO_HOT_ENABLED: "false"
        run: |
          docker compose up -d api
          for i in $(seq 1 30); do
            if curl -fsS http://127.0.0.1:8000/health; then exit 0; fi
            sleep 2
          done
          docker compose logs
          exit 1
      - name: Stop
        if: always()
        run: docker compose down -v

  security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
          cache: pip
      - run: python -m pip install pip-audit
      - run: pip-audit -r requirements.txt
      - run: python scripts/check_secrets.py
```

说明：

- `actions/checkout@v7` 与 `setup-python@v7` 沿用上游 0.2.0 的版本。若 GitHub 侧版本不可用，T9 调整为当时可用版本。
- Docker job 关闭所有采集器，只验证启动、迁移、API 健康，不访问第三方。
- `docker compose up -d api` 会拉起 `init`，验证 schema 初始化。
- `security` 不打印环境变量。
- `scripts/check_secrets.py` 只扫描 Git 跟踪文件，跳过自身与二进制文件；发现 `.env`、密钥模式或超过 1 MB 的非白名单文件时退出码非零。
- 可选增加 `docs` job 做 Markdown 链接检查，不作为 MVP 门禁。

### 13.2 发布

- 不自动发布 PyPI。
- 删除上游 `publish.yml` 与 `publish-manual.yml`，避免误发到 `chronicle-events`。
- MVP 验收后由人类确认，创建 `v0.1.0` annotated tag 与 GitHub Release。
- Release notes 从 `CHANGELOG.md` 提取。
- 是否发布到 PyPI 由人类另行决定，本期不做。

### 13.3 分支与提交

- 默认分支 `main`。
- 每个任务一个 commit，使用 Conventional Commits。
- 建议提交序列：

```text
chore: import Chronicle 0.2.0 baseline
docs: add requirements and technical design
feat: add collector interface and registry
feat: add RSS collector
feat: add Baidu hot search collector
feat: integrate multi-source collectors into pipeline
feat: add sources and health API
build: add Docker Compose deployment
feat: add optional LLM summary
ci: add quality, test, docker, and security jobs
docs: add README, collector guide, and compliance notes
chore: prepare v0.1.0 release
```

- 不把多个任务压成一个巨型 commit。
- 不提交 `.env`、数据库、覆盖率 HTML、模型缓存。

---

## 14. 实施计划 T0 到 T11

| 编号 | 任务 | 优先级 | 主要产出 | 关键文件 | 验收 | 规模 |
| --- | --- | --- | --- | --- | --- | --- |
| T0 | 基线导入与验证 | P0 | 可运行 Chronicle 基线 | 上游全部文件、`pyproject.toml`、`LICENSE` | 原测试通过；`chronicle demo` 3 事件 | M |
| T1 | 需求与技术方案 | P0 | 三份规划文档 | `docs/requirements.md`、`technical-design.md`、`implementation-plan.md` | 人类确认 | M |
| T2 | 采集器接口与注册表 | P0 | `RawDocument`、`BaseCollector`、registry | `collectors/base.py`、`errors.py`、`registry.py`、`tests/collectors/*` | 单元测试通过；核心不导入平台 | S |
| T3 | RSS 采集器 | P0 | 多 feed、重试、隔离、全文 | `collectors/rss.py`、fixtures、tests | mock 测试通过；单 feed 失败隔离 | M |
| T4 | 中文热搜采集器 | P0 | 百度默认，微博实验性 | `collectors/baidu.py`、`weibo.py`、fixtures、tests | fixture 解析、限频、robots、降级 | M |
| T5 | 流水线接入 | P0 | runner、schema v4、重复映射、CJK | `collectors/runner.py`、`db.py`、`pipeline.py`、`algos.py`、`embedding.py` | 多源 fixture 成簇；原有测试通过 | L |
| T6 | API 增强 | P0 | `/health`、`/sources`、timeline `raw_meta` | `apps/api/main.py`、`tests/test_sources_api.py` | API 测试通过；README 示例 | M |
| T7 | Docker 与配置 | P0 | 单命令启动、init、卷 | `Dockerfile`、`docker-compose.yml`、`.env.example` | compose config；CI Docker job | M |
| T8 | 可选 LLM 摘要 | P1 | 开关、回退、mock 测试 | `chronicle/timeline/summarize.py`、`tests/test_llm_summary.py` | 无密钥回退；密钥不泄漏 | S |
| T9 | CI 与开源模板 | P0 | CI、Issue/PR 模板、CONTRIBUTING | `.github/*`、`CONTRIBUTING.md`、`SECURITY.md` | CI 配置通过；本地检查通过 | M |
| T10 | README 与指南 | P0 | 定位、架构、快速开始、API、扩展、合规 | `README.md`、`docs/collector-guide.md`、`docs/compliance.md` | 文档评审 | M |
| T11 | 上架检查与报告 | P0 | 密钥体检、文件齐全、最终报告、tag | `scripts/check_secrets.py`、`docs/final-report.md`、`CHANGELOG.md` | DoD 全表；人类确认 tag | S |

### 14.1 阶段门禁

每个任务结束必须输出：

1. 完成项。
2. 变更文件。
3. 测试命令与结果。
4. 风险与未完成项。
5. 下一步。

任务未通过门禁不得进入下一任务。外部依赖阻塞时记录并降级，不伪造数据。

### 14.2 T0 特别说明

当前工作区只有空的 `.git`，没有基线文件。D-02 首选路径 A 由人类克隆；T0 实际执行时基线未到位，按用户指示采用路径 B 重建快照。

**路径 A（首选，人类执行）**：在网络可用环境克隆上游：

```bash
git clone --depth 1 https://github.com/dukeblue1994-glitch/chronicle.git .baseline/chronicle
```

Windows PowerShell 将文件复制到工作区，保留当前 `docs/`，不复制上游 `.git`：

```powershell
Get-ChildItem -LiteralPath .baseline\chronicle -Force |
  Where-Object { $_.Name -ne '.git' } |
  Copy-Item -Destination . -Recurse -Force
Remove-Item -LiteralPath .baseline -Recurse -Force
```

然后 Agent 执行：

```bash
python -m pip install -e ".[dev]"
pytest -q
chronicle demo --db data/baseline-demo.db
```

**路径 B（降级，实际执行）**：Agent 通过 GitHub Contents API 或可用镜像逐文件获取上游快照，重建目录，创建单个 `chore: import Chronicle 0.2.0 baseline` commit。该路径保留 LICENSE 与版权声明，但不保留上游逐条提交历史。T0 已按此路径完成，详见 `docs/reports/T0-baseline.md`。

无论哪条路径，T0 报告必须记录：

- 基线来源 URL 与 HEAD commit。
- 获取方式与时间。
- Python 版本。
- `pytest` 实际输出。
- 失败或跳过的测试及原因。

### 14.3 依赖关系

```text
T0 -> T2 -> T3 -> T4 -> T5 -> T6 -> T7 -> T9 -> T10 -> T11
T1 ------------------------^
T8 可在 T6 后并行
```

T1 是当前文档任务。D-01、D-02、D-04 已于 2026-11-12 确认；T0 已按路径 B 完成基线重建与验证，下一步进入 T2。

---

## 15. 文件级改动清单

### 15.1 新增

| 路径 | 任务 | 用途 |
| --- | --- | --- |
| `collectors/__init__.py` | T2 | 包导出 |
| `collectors/base.py` | T2 | RawDocument、BaseCollector、URL 工具 |
| `collectors/errors.py` | T2 | CollectorError、RobotsDeniedError |
| `collectors/registry.py` | T2 | 注册表与默认构建 |
| `collectors/rss.py` | T3 | RSS/Atom 采集器 |
| `collectors/baidu.py` | T4 | 百度热搜采集器 |
| `collectors/weibo.py` | T4 | 微博实验性适配器 |
| `collectors/runner.py` | T5 | 调度、限频、状态持久化 |
| `tests/collectors/__init__.py` | T2 | 测试包 |
| `tests/collectors/conftest.py` | T2 | fixture 与 mock client |
| `tests/collectors/test_base.py` | T2 | 模型与 URL 测试 |
| `tests/collectors/test_registry.py` | T2 | 注册表测试 |
| `tests/collectors/test_rss.py` | T3 | RSS 测试 |
| `tests/collectors/test_baidu.py` | T4 | 百度测试 |
| `tests/collectors/test_weibo.py` | T4 | 微博测试 |
| `tests/collectors/fixtures/rss_rss2.xml` | T3 | RSS fixture |
| `tests/collectors/fixtures/rss_atom.xml` | T3 | Atom fixture |
| `tests/collectors/fixtures/baidu_hot.json` | T4 | 百度 fixture |
| `tests/collectors/fixtures/weibo_hot.json` | T4 | 微博 fixture |
| `tests/test_collector_runner.py` | T5 | runner 集成测试 |
| `tests/test_multisource_pipeline.py` | T5 | 多源成簇测试 |
| `tests/test_sources_api.py` | T6 | `/sources` 与 `/health` 测试 |
| `tests/test_llm_summary.py` | T8 | LLM 回退测试 |
| `docs/requirements.md` | T1 | 需求单 |
| `docs/technical-design.md` | T1 | 技术方案 |
| `docs/implementation-plan.md` | T1 | 执行计划 |
| `docs/collector-guide.md` | T10 | 采集器扩展指南 |
| `docs/compliance.md` | T10 | 合规说明 |
| `docs/final-report.md` | T11 | 最终报告 |
| `scripts/check_secrets.py` | T9 | 密钥与大文件检查 |
| `.github/ISSUE_TEMPLATE/bug_report.yml` | T9 | Bug 模板 |
| `.github/ISSUE_TEMPLATE/feature_request.yml` | T9 | 功能模板 |
| `.github/ISSUE_TEMPLATE/collector_request.yml` | T9 | 采集器请求模板 |
| `.github/ISSUE_TEMPLATE/config.yml` | T9 | Issue 配置 |
| `.github/PULL_REQUEST_TEMPLATE.md` | T9 | PR 模板 |
| `CODE_OF_CONDUCT.md` | T9 | 社区行为准则 |
| `SECURITY.md` | T9 | 安全报告 |
| `CHANGELOG.md` | T11 | 变更日志 |

### 15.2 修改

| 路径 | 任务 | 改动 |
| --- | --- | --- |
| `README.md` | T10 | 中文为主，英文一句话简介，完整上架文档 |
| `LICENSE` | T0 | 保留上游版权，新增项目版权 |
| `pyproject.toml` | T0/T2 | 包名、版本、Python、依赖、脚本、`packages.find` 加入 `collectors*`、工具配置、markers |
| `requirements.txt` | T3 | 增加 feedparser，保持与 pyproject 同步 |
| `.env.example` | T7 | 新增采集、热搜、LLM 配置 |
| `Dockerfile` | T7 | 多阶段、非 root、健康检查 |
| `docker-compose.yml` | T7 | init、api、collector、scheduler、卷 |
| `.gitignore` | T11 | `.env`、data、模型缓存、覆盖率、`.baseline/` |
| `.dockerignore` | T7 | 排除测试、文档、数据、密钥 |
| `CONTRIBUTING.md` | T9 | 开发、测试、提交、采集器贡献流程 |
| `AGENTS.md` | T0 | 改写为项目级 Agent 指引，保留精确表述与无 em dash 规则 |
| `chronicle/__init__.py` | T0 | 版本 0.1.0 |
| `chronicle/config.py` | T2/T7 | 采集、热搜、LLM 配置 |
| `chronicle/storage/db.py` | T5 | schema v4、raw_meta、source_runs |
| `chronicle/cluster/pipeline.py` | T5 | 重复文档映射 |
| `chronicle/cluster/algos.py` | T5 | CJK MinHash token |
| `chronicle/nlp/embedding.py` | T5 | CJK TF-IDF |
| `chronicle/timeline/summarize.py` | T8 | 可选 LLM 与回退 |
| `apps/api/main.py` | T6 | `/health`、`/sources`、`raw_meta` |
| `apps/collector/run.py` | T5 | 改为 CollectorRunner 入口 |
| `tests/conftest.py` | T5 | 增加多源 fixture 与设置隔离 |
| `tests/test_api.py` | T6 | 适配 `/health` 新字段 |
| `tests/test_db.py` | T5 | schema v4 与 source_runs |
| `tests/test_release_regressions.py` | T5 | 增加 v3 到 v4 迁移，更新期望 |
| `tests/test_algos.py` | T5 | CJK token 与原有去重回归 |
| `tests/test_embedding.py` | T5 | CJK TF-IDF 回归 |
| `.github/workflows/ci.yml` | T9 | 重写 CI |
| `.gitignore` | T0/T11 | 基线导入时先加 `.baseline/`，收尾补齐 |

### 15.3 删除

| 路径 | 原因 |
| --- | --- |
| `.github/workflows/publish.yml` | 上游 PyPI 发布流程，指向 `chronicle-events`，本项目不自动发布 |
| `.github/workflows/publish-manual.yml` | 同上 |
| `Cropped Koala.png` | 上游 README 图片，本项目不使用，减小仓库体积 |
| `PUBLISH.md` | 上游发布指南，不适用；发布说明迁移到 `docs/` 或 README |

### 15.4 保留

- `chronicle/cluster/__init__.py`
- `chronicle/nlp/__init__.py`
- `chronicle/storage/__init__.py`
- `chronicle/timeline/__init__.py`
- `chronicle/logging.py`
- `chronicle/utils.py`
- `chronicle/cli.py`（仅必要时小改）
- `apps/scheduler/run.py`
- 原有测试文件（除必要适配外不删除）
- `MANIFEST.in`（如不再需要可在 T11 评估）

---

## 16. 验收对照

| DoD | 技术方案对应 | 验证命令/方式 | 当前状态 |
| --- | --- | --- | --- |
| DoD-1 Docker 启动与 `/health` | 第 11 节、CI docker job | `docker compose up -d api`，curl `/health` | 待 T7/CI |
| DoD-2 2 RSS + 1 热搜入库 | 第 5.5、5.6、12.3 节 | runner fixture 测试，`/sources` 输出 | 待 T3/T4/T5 |
| DoD-3 `/events` 与 timeline | 第 8 节 | API 测试，curl | 待 T6 |
| DoD-4 多源同一簇 | 第 7.4 节 | `pytest tests/test_multisource_pipeline.py` | 待 T5 |
| DoD-5 原测试与 mock 测试 | 第 12 节 | `pytest` | 待 T0 之后 |
| DoD-6 GitHub Actions | 第 13 节 | GitHub Actions run URL | 外部依赖 D-04 |
| DoD-7 README 完整 | 第 17 节 | 文档评审 | 待 T10 |
| DoD-8 无密钥、文件齐全 | 第 13、17 节 | `python scripts/check_secrets.py` | 待 T9/T11 |
| DoD-9 最终报告 | 第 18 节 | 人工评审 | 待 T11 |

---

## 17. 文档与开源治理

### 17.1 README 结构

1. 项目名与英文一句话简介。
2. 中文定位与核心特性。
3. 架构图与数据流。
4. 快速开始：本地与 Docker。
5. 配置说明与 `.env.example` 对照。
6. API 示例：`/health`、`/sources`、`/events`、`/timeline`、curl 与 JSON。
7. 采集器扩展指南摘要，链接 `docs/collector-guide.md`。
8. 合规说明摘要，链接 `docs/compliance.md`。
9. 测试、CI、项目结构。
10. 已知限制与后续路线。
11. 贡献、License、上游致谢。

英文一句话简介示例：

> EventTimelineEngine turns multi-source news feeds and hot-search lists into deduplicated, clustered, source-linked event timelines.

### 17.2 其他文件

| 文件 | 内容 |
| --- | --- |
| `CONTRIBUTING.md` | 环境、测试、格式、提交规范、采集器贡献、PR 检查清单 |
| `CODE_OF_CONDUCT.md` | Contributor Covenant 2.1，或链接官方文本 |
| `SECURITY.md` | 支持版本、漏洞报告方式、不要公开 issue 提交密钥 |
| Issue 模板 | Bug、功能请求、采集器请求；要求提供复现步骤与 fixture |
| PR 模板 | 变更摘要、测试命令、合规检查、密钥检查 |
| `CHANGELOG.md` | Keep a Changelog，v0.1.0 初始条目 |
| `docs/compliance.md` | robots、限频、公开数据、隐私、删除请求、免责声明 |
| `docs/collector-guide.md` | 从零新增采集器的完整示例 |

### 17.3 License 与归属

- 基线 MIT，Copyright (c) 2025 Nick Anderson。
- 新项目保留上述声明，并增加 `Copyright (c) 2026 EventTimelineEngine contributors`。
- README 明确“基于 Chronicle 0.2.0 的 MIT 代码”。
- 不删除上游版权头，不在宣传中暗示上游官方背书。

### 17.4 合规说明要点

- 只采集公开页面/接口，不采集登录后内容、Cookie、个人信息。
- 不绕过验证码、登录、付费墙、反爬。
- 遵守 robots；被禁止时记录 `blocked` 并停止。
- 默认最小间隔 300 秒，不高于平台合理频率。
- User-Agent 真实标识项目，不伪装浏览器。
- 平台接口变化时降级为 RSS，不伪造数据。
- 数据删除与纠错联系方式由维护者在 README 提供。
- 使用者需自行确认当地法律与平台条款。

---

## 18. 风险、回退与开放决策

### 18.1 技术风险

| 风险 | 可能性 | 影响 | 缓解 | 回退 |
| --- | --- | --- | --- | --- |
| 百度热搜接口变更 | 中 | 中文热搜中断 | 递归解析、fixture、状态告警、可禁用 | RSS 仍可用；微博适配器可替换 |
| robots 判定变化 | 中 | 热搜被 blocked | 运行时检查、明确状态、文档说明 | 关闭热搜，仅 RSS |
| 微博/知乎不可用 | 高 | FR-4 字面不满足 | 默认百度；微博实验性关闭 | 人类确认偏离或提供官方 API |
| 中文聚类效果不佳 | 中 | 事件簇质量低 | CJK token、字符 n-gram、可选多语言模型、fixture | 调整阈值；仅标题聚类 |
| 近重复映射引入错误 | 低 | 文档进错簇 | 只映射到代表文档；保留原测试；新增回归 | 关闭映射开关？MVP 不设开关，回退代码 |
| HDBSCAN 构建失败 | 中 | CI 失败 | 保留层次回退；固定版本；builder 装编译工具 | 使用 Agglomerative |
| SQLite 锁冲突 | 中 | 采集/聚类偶发失败 | WAL、busy timeout、init、短事务 | 降低并发；未来 PostgreSQL |
| Docker Compose 版本不兼容 | 中 | 启动失败 | README 注明 2.24+；提供旧版写法 | 复制 `.env` 并使用普通 env_file |
| 端口/权限问题 | 低 | API 不可访问 | 默认 127.0.0.1；文档说明 | 用户改 ports |
| 依赖供应链风险 | 低 | 安全事件 | 版本上限、pip-audit、Dependabot 可选 | 固定版本回退 |

### 18.2 执行风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 无基线文件 | T0 无法开始 | 人类克隆优先；Agent 重建降级 |
| shell 网络不可用 | 无法实时采集与克隆 | fixture/mock；live 手动；人类执行远程 |
| 无 Docker | 无法本地验证 DoD-1 | CI Docker job；人类主机 |
| 无 GitHub 凭证 | 无法 Fork/推送/CI/tag | 人类执行；Agent 提供命令与本地仓库 |
| 时间不足 | P1 未完成 | 优先 T0-T7、T9-T11；T8 可延后 |
| 平台条款变化 | 采集合规风险 | 默认百度、robots、限频、可禁用 |

### 18.3 决策记录

| 编号 | 决策 | 结论 | 状态 |
| --- | --- | --- | --- |
| D-01 | 中文热搜源 | 百度默认，微博实验性关闭 | 已确认（2026-11-12） |
| D-02 | 基线获取 | 人类克隆优先；实际采用 Agent 重建 | 已执行（降级路径 B） |
| D-03 | Docker 验证 | CI + 人类主机 | 已记录 |
| D-04 | GitHub 远程操作 | 人类 Fork/推送/跑 CI/tag | 已确认（2026-11-12） |
| D-05 | 是否打 v0.1.0 tag | 验收通过后确认 | 待验收 |

已确认决策的后果：若后续改变 D-01，需重新评估 FR-4 与合规；若改变 D-02，Agent 需改为快照重建并记录历史丢失；D-04 不由 Agent 执行，DoD-6 的 CI 证据需人类推送后生成。

---

## 19. 提交与阶段报告模板

每个任务结束时使用：

~~~markdown
## T<n> 阶段报告

### 完成项
- ...

### 变更文件
- ...

### 测试命令与结果
```bash
...
```
- 结果：...

### 风险与未完成项
- ...

### 下一步
- ...
~~~

提交信息使用 Conventional Commits：

- `feat:` 新功能
- `fix:` 修复
- `docs:` 文档
- `test:` 测试
- `build:` 构建/依赖
- `ci:` CI
- `chore:` 杂项

不把生成文件、数据库、密钥、模型缓存加入提交。

---

## 20. 附录

### 20.1 百度热搜 fixture 最小结构

```json
{
  "success": true,
  "data": {
    "cards": [
      {
        "content": [
          {
            "content": [
              {
                "word": "示例热搜一",
                "url": "https://www.baidu.com/s?wd=%E7%A4%BA%E4%BE%8B",
                "index": 1,
                "hotTag": "1",
                "labelTagName": "热"
              },
              {
                "word": "示例热搜二",
                "index": 2
              }
            ]
          }
        ]
      }
    ]
  }
}
```

解析器不依赖固定下标，只依赖 `word` 字段。

### 20.2 RSS fixture 最小结构

```xml
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Example Feed</title>
    <link>https://example.com</link>
    <item>
      <title>Acme launches X1 device</title>
      <link>https://example.com/x1</link>
      <guid>example-x1</guid>
      <pubDate>Wed, 12 Nov 2026 10:00:00 GMT</pubDate>
      <description>Acme announced the X1 device.</description>
    </item>
  </channel>
</rss>
```

### 20.3 新增采集器示例

```python
from collectors.base import BaseCollector, RawDocument


class ExampleCollector(BaseCollector):
    source_name = "example"
    kind = "other"
    priority = 50
    min_interval = 600

    def fetch(self) -> list[RawDocument]:
        self.last_warnings = []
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

注册：

```python
registry.register("example", ExampleCollector)
```

配置：

```dotenv
CHRONICLE_EXAMPLE_ENABLED=true
```

测试：

```python
def test_example_collector_returns_raw_document():
    collector = ExampleCollector(settings)
    docs = collector.fetch()
    assert docs[0].source == "example"
```

### 20.4 API curl 示例

```bash
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/sources
curl -s "http://127.0.0.1:8000/events?sort_by=size&limit=10"
curl -s "http://127.0.0.1:8000/events/ev-abc123/timeline"
```

---

## 21. 方案结论

本方案满足以下约束：

1. 不重写 Chronicle 的去重、聚类、时间线算法。
2. 平台逻辑集中在 `collectors/`，核心包不依赖具体平台。
3. 新采集器输出进入原流水线，多源文档保留在时间线。
4. 离线测试可覆盖核心验收，不依赖实时网络。
5. Docker、配置、CI、文档、开源治理文件均有明确落点。
6. 外部依赖与合规冲突被显式列出，不通过伪造数据绕过。

D-01、D-02、D-04 已于 2026-11-12 确认。T0 按路径 B 完成基线重建，T2 到 T11 已完成并验证 153 个测试；外部 Docker 与 GitHub Actions 验证仍待执行，详见 `docs/final-report.md`。
