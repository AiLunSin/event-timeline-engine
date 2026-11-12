# EventTimelineEngine 需求单

## 0. 文档信息

| 项目 | 内容 |
| --- | --- |
| 项目代号 | EventTimelineEngine |
| 仓库名 | `event-timeline-engine` |
| 需求单版本 | v1.1 |
| 文档状态 | 已实现（2026-11-12），待外部 Docker 与 CI 验证 |
| 基线项目 | Chronicle (`dukeblue1994-glitch/chronicle`) |
| 基线版本 | 0.2.0，main 分支 tree `3ff37b2a597d865dff027dc019f77d08ac78911e` |
| 默认技术栈 | Python 3.11+、FastAPI、SQLite、Sentence-Transformers、MinHash LSH、HDBSCAN、Docker Compose、pytest、GitHub Actions |
| License | MIT。基线已使用 MIT，保留原始版权声明，新增代码同样使用 MIT |
| 需求来源 | 用户提供的 v1.0 需求单 |
| 执行主体 | dsh Agent |
| 更新日期 | 2026-11-12 |

### 0.1 版本说明

v1.1 在 v1.0 的基础上做了以下澄清，不改变原始目标：

1. 基线获取首选人类克隆上游仓库；T0 实际执行时工作区没有基线，按用户“开始工作”的指示采用 Agent 按文件重建快照。该降级保留代码与 MIT 声明，不保留上游逐条提交历史。
2. 明确 FR-4 的现实约束：截至 2026-11-12，微博热搜公开接口返回 403 且 robots.txt 对通用 UA 禁止抓取；知乎热榜接口返回 401 且 robots.txt 同样禁止。已确认以百度热搜作为默认中文热搜源，微博适配器作为默认关闭的实验性选项。
3. 明确去重与多源时间线的关系：近重复文档不应被直接丢弃，而应映射到代表文档所属事件簇，既避免重复计算，又保留多源时间线。
4. 明确本机环境限制：当前 Agent 环境没有 Docker CLI，且 shell 出站 HTTPS 不可用。Docker 启动与实时采集需要 CI 或人类主机验证，离线测试使用固定 fixture。
5. 明确 GitHub Fork、推送、Actions 运行、打 tag 由人类执行；Agent 准备本地仓库与操作说明。

---

## 1. 背景与项目定位

Chronicle 已具备“新闻流 → 去重 → 事件聚类 → 时间线 API”的核心能力，但采集源只有 Hacker News，缺少可插拔采集器、RSS、中文平台热搜和采集状态可观测性。

本项目定位为：

> 一个“内核强大、采集灵活、易于集成”的互联网事件整理引擎。它将多平台信息流自动转化为结构化、可追溯的事件簇与时间线，并通过 FastAPI 暴露能力。

核心差异化：

1. 保留并复用 Chronicle 的去重、聚类、时间线内核，不重写核心算法。
2. 扩展 RSS 与至少一个中文平台热搜采集器。
3. 提供可插拔采集器接口，社区新增平台不需要修改核心流水线。
4. 保持轻量部署，`docker compose up` 可启动完整服务。

---

## 2. 目标与非目标

### 2.1 目标

| 编号 | 目标 |
| --- | --- |
| G-1 | 在 Chronicle 0.2.0 基线上跑通原有测试与核心能力 |
| G-2 | 采集器与核心流水线解耦，平台逻辑只存在于 `collectors/` |
| G-3 | 支持多 RSS 源与一个中文平台热搜源，单源失败不影响其他源 |
| G-4 | 多源文档进入原 MinHash LSH 去重、HDBSCAN 聚类、时间线 API |
| G-5 | 提供稳定 API、配置、Docker Compose、测试、CI 与开源治理文件 |
| G-6 | 形成可上架 GitHub 的 v0.1.0 MVP |

### 2.2 非目标

- 不做完整前端仪表盘，FastAPI 自动文档作为轻量界面。
- 不做飞书、钉钉、Telegram 等多通道推送。
- 不训练或微调大模型。LLM 摘要为可选增强，不阻塞 MVP。
- 不承诺绕过平台反爬、登录、验证码或付费墙。
- 不做用户系统、权限系统、多租户。
- 不做无限流式事件模型。当前仍采用“最近批次”聚类。

---

## 3. 术语

| 术语 | 定义 |
| --- | --- |
| RawDocument | 采集器输出的标准化文档，至少包含标题、URL、正文、发布时间、来源、原始元数据 |
| Collector | 采集器，只负责取数并标准化，不写数据库、不做聚类 |
| Source | 逻辑来源，例如 `rss:example.com`、`baidu_hot`、`hn` |
| Event / Event Cluster | 由聚类算法产生的事件簇，由若干文档组成 |
| Timeline | 同一事件簇内按发布时间升序排列的文档列表 |
| SourceRun | 一次采集器运行的状态记录，包含成功、失败、文档数、耗时、错误摘要 |
| 热点源 | 平台热搜榜单类来源，优先级高于普通 RSS |
| 实验性采集器 | 外部接口可能变化或被 robots 限制，默认关闭或不纳入 DoD 的采集器 |

---

## 4. 用户故事

| 编号 | 用户故事 | 验收信号 |
| --- | --- | --- |
| US-1 | 作为开发者，我可以 `docker compose up` 后访问 `/events` 看到聚类后的事件列表 | 服务启动，`/health` 正常，`/events` 返回 JSON |
| US-2 | 作为开发者，我可以访问 `/events/{id}/timeline` 看到按时间排序的时间线 | 文档按 `ts` 升序返回 |
| US-3 | 作为使用者，我可以配置 RSS 源和平台热搜源，系统自动采集并归并同一事件 | 两个 RSS 与一个热搜 fixture 形成同一事件簇 |
| US-4 | 作为社区贡献者，我可以按采集器接口新增平台，而不修改核心聚类逻辑 | 新采集器只需实现接口并注册 |
| US-5 | 作为维护者，我可以依靠 CI 和测试确认变更没有破坏核心功能 | 原有测试与新增测试全部通过 |

---

## 5. 功能需求

### FR-1 基线保留（P0）

**要求**

1. 以 Chronicle 0.2.0 为基线，保留 `chronicle/`、`apps/`、`tests/` 的核心结构与行为。
2. 保留 MinHash LSH 去重、HDBSCAN 聚类及层次聚类回退、时间线构建、SQLite 持久化、FastAPI API。
3. 保留原有测试。依赖外部服务或不可用环境的测试标记为 skip，不得删除。
4. 允许对核心流水线做最小接入改动，但不得替换算法或重写核心模块。
5. Python 版本目标为 3.11+。

**验收**

- 原有测试全部运行；不可运行项有明确 skip 原因。
- `pytest` 通过。
- `chronicle demo --db <new.db>` 能离线生成 3 个事件。
- 原有 API `/events`、`/events/{id}`、`/events/{id}/timeline` 行为不回退。

**风险说明**

当前工作区为空仓库，尚无可运行基线。T0 必须先完成基线导入，详见 D-02。

---

### FR-2 可插拔采集器接口（P0）

**要求**

1. 定义 `RawDocument`，至少包含以下字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `title` | `str` | 是 | 文档标题，空标题文档应跳过或降级 |
| `url` | `str` | 是 | 原文链接，仅允许 http/https |
| `content` | `str` | 否 | 正文或摘要，缺省为空字符串 |
| `published_at` | `datetime \| None` | 否 | 发布时间，统一转 UTC |
| `source` | `str` | 是 | 逻辑来源名，例如 `rss:example.com` |
| `raw_meta` | `dict` | 否 | 原始元数据，JSON 可序列化 |
| `external_id` | `str \| None` | 否 | 来源内稳定 ID，缺省由规范化 URL 派生 |

2. 定义 `BaseCollector` 抽象类，至少包含：

```python
class BaseCollector(ABC):
    source_name: ClassVar[str]
    priority: ClassVar[int] = 50
    min_interval: ClassVar[int] = 300
    experimental: ClassVar[bool] = False

    @abstractmethod
    def fetch(self) -> list[RawDocument]: ...

    def health_check(self) -> bool: ...
```

3. 采集器通过配置注册和启用，核心流水线不得出现微博、知乎、百度、RSS 等平台分支。
4. `fetch()` 为同步接口，单个采集器内部可以使用 `httpx.Client`。返回值只包含标准化文档，不写数据库。
5. `health_check()` 只做配置和本地状态检查，不发起网络请求，避免 `/sources` 因外网抖动超时。

**验收**

- 采集器接口有单元测试。
- 用假采集器注册后，runner 能处理其输出。
- 核心模块 `chronicle/cluster/*` 不导入任何 `collectors.*` 平台模块。

---

### FR-3 RSS 采集器（P0）

**要求**

1. 从环境变量读取多个 RSS/Atom URL，使用 JSON 数组格式，例如：

```dotenv
CHRONICLE_RSS_FEEDS=["https://example.com/feed.xml","https://example.org/rss"]
```

2. 每个 feed 独立设置超时、重试与异常处理。单个 feed 失败不能影响其他 feed。
3. 支持重试：仅对超时、连接错误、429、5xx 重试；4xx（除 429）不重试。
4. 输出符合 `RawDocument`，并保留 feed URL、feed 标题、entry id 等 `raw_meta`。
5. 可选抓取原文全文。默认开启，但要有每篇超时、最大字符数和失败降级。
6. 单次采集有每 feed 条数上限，默认 20，避免大 feed 拖垮流水线。
7. 同一批次内按规范化 URL 去重。

**验收**

- 使用本地 RSS 2.0 与 Atom fixture，不依赖真实网络。
- mock 一个 feed 返回 500、另一个正常，正常 feed 的文档仍被返回。
- 重试次数、超时、全文抓取开关有测试。
- 单源失败写入 `source_runs` 的 warnings/error，不阻塞 runner。

---

### FR-4 中文平台热搜采集器（P0）

**原始要求**

至少实现一个平台：微博热搜或知乎热榜，二选一。必须限频、设置 User-Agent、失败降级并记录日志；不抓取隐私数据；不绕过登录或验证码。

**2026-11-12 可行性核查**

| 候选 | 公开接口观察 | robots.txt 观察 | 结论 |
| --- | --- | --- | --- |
| 微博热搜 | `https://weibo.com/ajax/side/hotSearch` 返回 403 | 通用 UA `Disallow: /` | 不作为默认源 |
| 知乎热榜 | `https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total` 返回 401，需要身份 | 通用 UA `Disallow: /` | 不作为默认源 |
| 百度热搜 | `https://top.baidu.com/api/board?platform=wise&tab=realtime` 返回 200 JSON | `robots.txt` 返回 404，未声明限制 | 建议作为默认源 |

以上结果来自 Agent 当前网络环境的只读探测，不同地区、不同时间可能变化。采集器仍必须做运行时 robots 检查和失败降级。

**已确认方案（D-01，2026-11-12）**

1. 默认实现 `baidu_hot` 采集器，满足“至少一个中文平台热搜源”的目标。
2. 同时提供 `weibo_hot` 实验性适配器，默认关闭，启用前做 robots 检查；若 robots 禁止则返回 `blocked` 状态，不强行抓取。
3. 不实现知乎爬虫。若未来需要，优先走官方 API 或授权数据源。
4. 如果人类坚持微博或知乎作为唯一 P0 源，需要接受以下至少一项：官方 API 凭证、数据授权、或该源在默认配置下不可用的现实。

**通用要求**

1. 默认最小采集间隔 300 秒，可配置但不得低于 60 秒。
2. 设置清晰的 User-Agent，包含项目名和仓库地址，不使用浏览器伪装。
3. 请求超时、重试、熔断与连续失败冷却。
4. 不发送 Cookie，不携带登录态，不绕过验证码、登录或付费墙。
5. 只采集公开榜单的标题、链接、排名、标签等字段，不采集用户个人信息。
6. 运行前检查目标站点 robots.txt；被禁止时记录 `blocked`，返回空列表并降级。
7. 单条榜单解析失败只跳过该条，不影响整批。
8. 采集状态写入 `source_runs`，`/sources` 可查。

**验收**

- 使用固定 JSON fixture，不依赖实时网络。
- 能解析前 N 条，生成合法 `RawDocument`。
- 429、超时、非 JSON、字段缺失时降级并记录状态。
- 限频逻辑有测试。
- 默认识别 robots 结果；被禁止时不发请求。
- 实时冒烟测试标记为 `live`，默认跳过。

---

### FR-5 流水线接入（P0）

**要求**

1. 所有采集器输出通过统一 runner 写入 `docs` 表，再进入原去重、聚类、时间线流程。
2. 保留 MinHash LSH 去重与 HDBSCAN 聚类；HDBSCAN 不可用时回退层次聚类。
3. 同一事件的多源报道应尽量进入同一事件簇。
4. 近重复文档不应被直接丢弃。代表文档参与向量化和聚类，重复文档映射到代表文档所在簇，从而保留多源时间线。
5. 采集调度支持优先级：热点源优先，普通 RSS 次之。
6. 避免重复内容重复进入分析链路：来源内 upsert、批次内 URL 去重、近重复映射。
7. 单次聚类仍使用 `CHRONICLE_CLUSTER_BATCH_SIZE` 限制处理量。

**验收**

- 固定 fixture 包含 2 个 RSS 来源和 1 个热搜来源，至少形成一个包含 2 个以上来源的事件簇。
- 时间线返回该簇全部文档，按 `ts` 升序。
- 原有去重、聚类、空输入、噪声、回退测试全部通过。
- 中文标题的相似度计算有专项测试，不因分词问题退化为整句单 token。

**核心改动边界**

允许的最小改动：

- `chronicle/cluster/pipeline.py`：重复文档到代表文档簇的映射。
- `chronicle/cluster/algos.py`：CJK 文本的 MinHash token 化。
- `chronicle/nlp/embedding.py`：CJK 文本的 TF-IDF 分析器。
- `chronicle/storage/db.py`：schema v4、`raw_meta`、`source_runs`。

不修改 HDBSCAN 调用方式、不替换 MinHash LSH、不重写时间线 API 语义。

---

### FR-6 API（P0）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 服务存活与数据库状态 |
| GET | `/ready` | 数据库就绪检查，数据库不可用时 503 |
| GET | `/sources` | 已注册采集器及最近一次采集状态 |
| GET | `/events` | 事件簇列表，支持规模、置信度、最新时间排序 |
| GET | `/events/{id}` | 单个事件详情 |
| GET | `/events/{id}/timeline` | 按发布时间升序的文档时间线 |
| GET | `/stats` | 语料统计 |
| GET | `/docs` | OpenAPI 文档 |

**要求**

1. `/health` 返回服务版本、总体状态、数据库连接与 schema 版本。数据库不可用时返回 HTTP 200 且 `status=degraded`，供存活探针使用；`/ready` 返回 503。
2. `/sources` 不发起网络请求，只返回注册信息、启用状态、实验性标记、最近一次 `SourceRun`。
3. `/events` 保持现有参数与响应字段，新增字段必须是向后兼容的增量字段。
4. `/events/{id}/timeline` 文档按 `(ts, id)` 升序。
5. 响应模型使用 Pydantic 固定，README 给出 curl 与 JSON 示例。
6. 错误响应不泄露数据库路径、堆栈、密钥或内部 URL 凭证。

**验收**

- API 单元测试覆盖正常、空数据、404、422、数据库故障降级。
- `/sources` 在无采集记录时返回 `last_run: null`。
- `/health` 与 `/ready` 语义有测试。
- README 示例可直接复制运行。

---

### FR-7 摘要（P1）

**要求**

1. 默认使用抽取式摘要，保持离线可用。
2. 可选接入 OpenAI 兼容的 LLM 摘要，通过环境变量开关控制。
3. 无密钥、开关关闭、请求失败、超时、返回异常时自动回退抽取式摘要。
4. 密钥只能来自环境变量，不得写入代码、日志、测试 fixture 或仓库。
5. 不强制依赖付费 LLM，不因 LLM 不可用阻塞事件与时间线 API。

**验收**

- 默认配置下不发起任何 LLM 网络请求。
- mock 成功、401、500、超时四种情况，均有测试。
- 无密钥时摘要结果与纯抽取式一致。
- 日志不出现密钥。

---

### FR-8 配置与部署（P0）

**要求**

1. 提供 `.env.example`，覆盖数据库、RSS、采集开关、限频、聚类、日志、可选 LLM。
2. 提供 `Dockerfile` 与 `docker-compose.yml`，支持单命令启动 API、采集器、调度器。
3. SQLite 使用命名数据卷持久化。
4. 首次启动先执行 schema 初始化，避免多个进程并发迁移。
5. 容器以非 root 用户运行。
6. 默认不下载 Sentence-Transformers 模型；需要语义模式时通过可选依赖和配置开启。
7. 提供本地开发启动方式，不强制 Docker。

**验收**

- `docker compose config` 通过。
- CI 中构建镜像并启动 API，`/health` 返回正常。
- 人类 Docker 主机执行 `docker compose up --build` 后，API 可访问，数据卷持久化。
- `.env` 不在版本控制中。

---

## 6. 非功能需求

| 类别 | 要求 |
| --- | --- |
| 可维护性 | 采集器与核心算法解耦；新增平台不改 `chronicle/cluster/*` 的算法实现 |
| 可测试性 | 采集器全部使用 fixture 或 mock，不依赖真实网络；核心流水线有离线集成测试 |
| 稳定性 | 单源失败隔离；HTTP 超时；连续失败冷却；SQLite WAL 与 busy timeout |
| 合规性 | 遵守 robots；默认限频不低于 60 秒；仅公开信息；不采集隐私；不绕过登录/验证码 |
| 可复现性 | README 提供从零到跑通的完整步骤；依赖版本有上限 |
| 代码质量 | Ruff、Black、mypy、pytest 通过 |
| 安全 | 不提交密钥；`.env` 被忽略；CI 做密钥模式扫描；日志脱敏 |
| 可观测性 | 结构化日志；`source_runs` 记录每次采集状态；`/sources` 可查 |
| 性能 | 单次聚类受 batch size 限制；RSS 每 feed 条数受限；热搜只取前 N 条 |
| 兼容性 | API 只做增量字段；SQLite schema 自动迁移；旧数据库可升级 |

---

## 7. 数据与接口不变量

1. `docs(source, external_id)` 唯一。同一来源同一 ID 的文档执行 upsert。
2. `ts` 为 UTC Unix 秒，允许未来时间但应在采集层校正明显异常。
3. `clusters.doc_id` 唯一，一个文档最多属于一个事件簇。
4. 事件 ID 由簇内代表文档 ID 排序后哈希得到。簇成员变化会产生新 ID，这是当前基线的已知行为，本期不改为稳定事件表。
5. 时间线按 `(ts, id)` 升序。
6. `source_runs.source` 唯一，保存最近一次运行状态。
7. 所有 API 时间戳均为 Unix 秒，不使用本地时区字符串。

---

## 8. 验收标准（Definition of Done）

| 编号 | 验收项 | 验证方式 | 计划证据 |
| --- | --- | --- | --- |
| DoD-1 | `docker compose up` 后服务启动，`/health` 正常 | CI Docker job；人类 Docker 主机 | CI 日志、curl 输出 |
| DoD-2 | 至少 2 个 RSS 源 + 1 个平台热搜源可采集入库 | 离线 fixture 集成测试；实时 smoke 可选 | runner 测试、`/sources` 输出 |
| DoD-3 | `/events` 至少一个事件簇；`/timeline` 按时间排序 | API 测试 + fixture 数据库 | pytest 结果、curl 示例 |
| DoD-4 | 同一事件多源报道进入同一簇 | 固定 fixture，不依赖网络 | `tests/test_multisource_pipeline.py` |
| DoD-5 | 原 Chronicle 测试通过；新增采集器有 mock 测试 | `pytest` | 测试输出、覆盖率 |
| DoD-6 | GitHub Actions CI 通过 | GitHub Actions | CI run URL，待人类推送后生成 |
| DoD-7 | README 包含定位、架构、快速开始、配置、API、扩展指南、合规说明 | 文档评审 | README 与 docs |
| DoD-8 | 无密钥、无 `.env`、无大文件；LICENSE、CONTRIBUTING、模板齐全 | 脚本检查 + 人工复核 | 检查输出、文件清单 |
| DoD-9 | 最终报告包含变更、测试、未完成项、风险与后续建议 | 人工评审 | `docs/final-report.md` |

---

## 9. 风险与回退

| 风险 | 影响 | 回退策略 |
| --- | --- | --- |
| 微博/知乎接口不可用或不符 robots | FR-4 无法按字面完成 | 默认使用百度热搜；微博适配器实验性关闭；保留 RSS P0 |
| 百度热搜接口变更 | 中文热搜采集中断 | 解析器容错、fixture 回归、采集器可禁用；RSS 不受影响 |
| HDBSCAN 安装或运行失败 | 聚类不可用 | 保留层次聚类回退；CI 覆盖两种路径 |
| 中文分词效果差 | 事件簇质量低 | TF-IDF 字符 n-gram、MinHash CJK 3-gram；可选多语言模型 |
| 近重复文档被丢弃 | 时间线缺少来源 | 重复文档映射到代表文档簇，保留在时间线 |
| SQLite 多进程写冲突 | 采集或聚类失败 | WAL、busy timeout、init 服务、失败重试 |
| 原测试依赖外部服务 | T0 无法全绿 | 标记 skip 并记录原因，不删除测试；新增离线 mock 覆盖 |
| 本机无 Docker | DoD-1 无法本地验证 | CI Docker job；人类主机验证 |
| shell 网络不可用 | 采集器无法实时冒烟 | 固定 fixture + mock；live 测试默认跳过 |
| 无 GitHub 凭证 | 无法 Fork、推送、跑 CI、打 tag | 人类执行远程操作；Agent 提供本地仓库与命令清单 |
| 大模型下载慢或不可用 | 语义模式不可用 | 默认 TF-IDF；语义模式为可选依赖 |
| 密钥泄露 | 安全事故 | `.env` 忽略、CI 扫描、日志脱敏、只从环境读取 |

---

## 10. 假设与决策记录

| 编号 | 事项 | 决策/默认 | 状态 |
| --- | --- | --- | --- |
| A-01 | License 使用 MIT | 基线已是 MIT，保留 Nick Anderson 版权声明，新增项目版权 | 已记录 |
| A-02 | Python 目标版本 | 3.11+，CI 覆盖 3.11、3.12、3.13 | 已记录 |
| A-03 | 仓库名与默认分支 | `event-timeline-engine`，`main` | 默认采用 |
| A-04 | 不做前端 | FastAPI `/docs` 作为界面 | 已记录 |
| D-01 | 中文热搜源 | 百度热搜默认；微博实验性关闭；知乎不实现 | 已确认（2026-11-12） |
| D-02 | 基线获取方式 | 首选人类克隆；实际 T0 采用 Agent 重建快照，保留代码与 MIT 声明，不保留上游提交历史 | 已执行（降级路径 B） |
| D-03 | Docker 验证方式 | CI + 人类 Docker 主机；Agent 本机无 Docker | 已记录 |
| D-04 | GitHub 远程操作 | 人类执行 Fork/推送/CI/tag；Agent 准备本地仓库与命令 | 已确认（2026-11-12） |
| D-05 | 是否打 `v0.1.0` tag | MVP 验收通过后由人类确认 | 待验收时确认 |

---

## 11. 交付物

1. 可运行的本地仓库，包含基线代码、采集器、API、配置、测试、Docker 与文档。
2. `docs/requirements.md`：本需求单。
3. `docs/technical-design.md`：技术方案。
4. `docs/implementation-plan.md`：执行计划与文件清单。
5. `docs/final-report.md`：最终变更、测试结果、验收对照、风险与后续路线。
6. GitHub 仓库所需的 README、LICENSE、CONTRIBUTING、CODE_OF_CONDUCT、SECURITY、Issue/PR 模板、CI workflow。
7. 测试报告与 CI 通过记录，CI 记录需在人类推送后生成。

---

## 12. 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v1.0 | 2026-11-12 | 用户提供原始需求 |
| v1.1 | 2026-11-12 | 形式化需求；补充基线获取、FR-4 可行性、重复文档映射、环境限制、待确认事项 |
| v1.1-confirmed | 2026-11-12 | 确认 D-01 百度热搜、D-02 人类克隆基线、D-04 人类执行 GitHub 远程操作 |
| v1.1-t0 | 2026-11-12 | T0 采用路径 B 重建基线；原测试 71 passed；记录在 `docs/reports/T0-baseline.md` |
