# EventTimelineEngine 执行计划

## 0. 当前状态

| 项目 | 状态 |
| --- | --- |
| 需求单 | 已完成，`docs/requirements.md` v1.1 |
| 技术方案 | 已完成，`docs/technical-design.md` v1.0 |
| 代码实现 | 已完成（T2 到 T11） |
| 基线导入 | 已完成（路径 B 重建），原测试通过 |
| 决策 | D-01、D-02、D-04 已确认；D-02 实际采用降级路径 B |
| 测试 | 153 passed，覆盖率 80% |
| Docker 验证 | 配置已完成，本机无 Docker CLI，待外部验证 |
| GitHub 远程操作 | 待人类执行，D-04 已确认 |

T0 到 T11 已完成本地实现与验证。剩余事项是 Docker 实际启动、GitHub Actions 运行与 `v0.1.0` tag 确认，详见 `docs/final-report.md`。

---

## 1. 已确认事项与待办

| 编号 | 事项 | 结论 | 状态 |
| --- | --- | --- | --- |
| D-01 | 中文热搜源 | 百度热搜默认，微博实验性关闭，知乎不实现 | 已确认（2026-11-12） |
| D-02 | 基线获取 | 首选人类克隆；实际采用 Agent 重建快照，保留代码与 MIT 声明，不保留上游提交历史 | 已执行（路径 B） |
| D-04 | GitHub 远程 | 人类 Fork、推送、运行 Actions、打 tag | 已确认（2026-11-12） |
| D-05 | v0.1.0 tag | MVP 验收通过后再打 | 待验收时确认 |

T0 到 T11 已完成。当前进入外部验证与上架阶段，本地无阻塞项。

---

## 2. 执行原则

1. 先读后写。每个任务开始前先读相关文件与测试。
2. 小步提交。一个任务一个 commit，不一次性重写。
3. 测试优先。每个功能附带或更新测试，提交前运行格式、类型、测试。
4. 失败降级。外部接口不稳定时标记实验性或关闭，不伪造网络数据。
5. 不碰无关文件。不删除原有测试，不改与任务无关的模块。
6. 不泄密。密钥只从环境变量读取，`.env` 不提交。
7. 阶段报告。每个任务输出完成项、文件、测试命令与结果、风险、下一步。
8. 不确定时选最小可行实现，并把待确认项写入报告。

---

## 3. 阶段执行清单

### T0 基线导入与验证

**目标**：得到可运行的 Chronicle 0.2.0 基线，记录真实测试结果。

**状态**：已完成（2026-11-12，降级路径 B）。

**实际执行**

1. 工作区没有基线，人类克隆未执行。Agent 通过 GitHub raw 镜像重建 35 个源码/元数据文件与 8 个测试文件。
2. Python 3.13.9。shell 出站 HTTPS 不可用，使用本地 wheelhouse 安装测试依赖；hdbscan 为 0.8.44。
3. 运行 `python -m pytest -q -p no:cacheprovider --basetemp=.tmp\pytest-base-3`，结果 71 passed, 1 warning。
4. 运行 `python -m chronicle.cli demo --db data\baseline-demo.db`，结果 12 documents / 3 events / schema 3。
5. 默认分支为 `main`，基线 commit 为 `3f6a901`。
6. 详细记录见 `docs/reports/T0-baseline.md`。

**门禁**

- 原有测试通过，无跳过，无删除。
- `chronicle demo` 产生 3 个事件、12 篇文档。
- 提交信息符合 Conventional Commits。

**偏差与风险**

- 未保留上游逐条提交历史，仅保留代码、测试与 MIT 声明。
- 本地依赖来自镜像与手工 wheel 安装，CI 仍需用真实 `pip install -e ".[dev]"` 验证。
- 本机无 Docker，DoD-1 仍需 CI 或人类主机验证。

---

### T1 需求与技术方案

**目标**：完成需求单、技术方案、执行计划，并记录人类决策。

**状态**：三份文档已完成；D-01、D-02、D-04 已确认。

**门禁**

- 需求覆盖 FR-1 到 FR-8 与 NFR。
- 技术方案包含架构、接口、schema、API、配置、测试、CI、文件清单、风险。
- 明确列出 D-01、D-02、D-04 及其确认结果。

**下一步**

- T1 已完成，文档已随实现同步更新；进入外部验证阶段。

---

### T2 采集器接口与注册表

**目标**：实现 `RawDocument`、`BaseCollector`、registry，并有单元测试。

**文件**

- 新增 `collectors/__init__.py`、`base.py`、`errors.py`、`registry.py`
- 新增 `tests/collectors/conftest.py`、`test_base.py`、`test_registry.py`
- 修改 `chronicle/config.py`（先加开关字段）

**步骤**

1. 实现 URL 规范化与 `external_id` 派生。
2. 实现 `RawDocument` 校验与 `to_doc_row()`。
3. 实现 `BaseCollector` 与 `health_check()` 约定。
4. 实现 registry 注册、去重、按 priority 排序。
5. 写单元测试：非法 URL、无时区时间、URL 追踪参数、重复注册、排序。
6. 运行：

```bash
ruff check collectors tests/collectors
black --check collectors tests/collectors
mypy collectors
pytest -q tests/collectors/test_base.py tests/collectors/test_registry.py
```

**门禁**

- 测试通过。
- `chronicle/cluster/*` 没有导入 `collectors.*`。
- 没有网络请求。

---

### T3 RSS 采集器

**目标**：多 feed、超时、重试、失败隔离、全文可选、fixture 测试。

**文件**

- 新增 `collectors/rss.py`
- 新增 `tests/collectors/test_rss.py`
- 新增 `tests/collectors/fixtures/rss_rss2.xml`、`rss_atom.xml`
- 修改 `chronicle/config.py`、`requirements.txt`、`pyproject.toml`

**步骤**

1. 增加 `feedparser` 依赖。
2. 实现 `RSSCollector`，每个 feed 独立 `try/except`。
3. 实现 429/5xx/超时重试，4xx 不重试。
4. 实现正文提取与截断，全文抓取可关闭。
5. 实现批次内 URL 去重。
6. 写 mock 测试：正常、500 隔离、429 重试、4xx 不重试、超时、全文开关、空 feed。
7. 运行：

```bash
pytest -q tests/collectors/test_rss.py
```

**门禁**

- 单 feed 失败不影响其他 feed。
- 所有测试不访问真实网络。
- `last_warnings` 有内容，runner 可记录为 `partial`。

---

### T4 中文热搜采集器

**目标**：百度热搜默认可用，微博实验性关闭，限频、robots、降级、fixture 测试。

**文件**

- 新增 `collectors/baidu.py`、`collectors/weibo.py`
- 新增 `tests/collectors/test_baidu.py`、`test_weibo.py`
- 新增 `tests/collectors/fixtures/baidu_hot.json`、`weibo_hot.json`
- 修改 `chronicle/config.py`

**步骤**

1. 实现递归榜单解析，不写死下标。
2. 实现 `external_id` 日期桶、`raw_meta` 排名与标签。
3. 实现 robots 检查与 `RobotsDeniedError`。
4. 实现限频、超时、重试、429 处理。
5. 微博适配器默认关闭，robots 禁止时返回 blocked。
6. 写测试：正常、缺失 URL、空 word、非 JSON、429、robots 禁止、限频。
7. 可选实时冒烟：

```bash
pytest -q -m live tests/collectors/test_baidu.py
```

实时测试失败不阻塞 MVP，记录原因。

**门禁**

- 百度 fixture 解析通过。
- robots 禁止时不发请求。
- 微博默认配置下不会产生网络请求。
- 状态可被 runner 记录。

---

### T5 流水线接入

**目标**：runner、SQLite v4、重复文档映射、CJK 适配、多源成簇测试。

**文件**

- 新增 `collectors/runner.py`
- 新增 `tests/test_collector_runner.py`、`tests/test_multisource_pipeline.py`
- 修改 `chronicle/storage/db.py`、`chronicle/cluster/pipeline.py`、`chronicle/cluster/algos.py`、`chronicle/nlp/embedding.py`
- 修改 `apps/collector/run.py`
- 修改 `tests/test_db.py`、`tests/test_release_regressions.py`、`tests/test_algos.py`、`tests/test_embedding.py`
- 修改 `tests/conftest.py`

**步骤**

1. 实现 schema v4：`docs.raw_meta`、`source_runs`、迁移与回滚测试。
2. 实现 `insert_doc` 的 `raw_meta` 序列化。
3. 实现 `upsert_source_run`、`get_source_runs`。
4. 实现 runner：到期判断、优先级、超时、失败隔离、状态持久化、冷却。
5. 修改 `run_batch`：重复文档映射到代表文档簇。
6. 实现 CJK MinHash token 与 TF-IDF 字符 n-gram。
7. 修改 `apps/collector/run.py`：构建 registry，运行 runner 循环。
8. 写多源 fixture 测试：2 RSS + 1 热搜形成同一簇，时间线包含全部文档。
9. 运行：

```bash
pytest -q
```

**门禁**

- 原有测试全部通过。
- 新增多源测试通过。
- 迁移测试覆盖 v3 到 v4。
- 近重复文档没有从时间线消失。
- 单采集器异常不影响后续采集器。

**风险**

- 原有 `test_offline_demo_creates_three_events` 对事件数敏感。若 CJK 适配或映射改变 demo 结果，先检查是否合理，不放宽断言掩盖回归。
- HDBSCAN 在不同平台结果可能不同。多源测试使用 TF-IDF 和明确构造的向量，避免依赖随机性。

---

### T6 API 增强

**目标**：`/health` 含数据库状态，`/sources` 可用，timeline 含 `raw_meta`。

**文件**

- 修改 `apps/api/main.py`
- 新增 `tests/test_sources_api.py`
- 修改 `tests/test_api.py`

**步骤**

1. 扩展 `HealthResponse`，数据库故障返回 200 + degraded。
2. 保持 `/ready` 503 语义。
3. 实现 `/sources`，注册表 + `source_runs`，不访问网络。
4. `EventDoc` 增加可选 `raw_meta`，数据库查询解析 JSON。
5. 写测试：正常、无记录、数据库故障、timeline 排序、404、422。
6. 运行：

```bash
pytest -q tests/test_api.py tests/test_sources_api.py
```

**门禁**

- API 响应不泄露数据库路径。
- `/sources` 无记录返回 `last_run: null`。
- `/health` 与 `/ready` 语义区分清楚。
- 原有 API 测试通过。

---

### T7 Docker 与配置

**目标**：`docker compose up` 可启动，init 迁移、数据卷、非 root、健康检查。

**文件**

- 修改 `Dockerfile`、`docker-compose.yml`、`.env.example`、`.dockerignore`
- 修改 `chronicle/config.py`（如 T2 未完成）

**步骤**

1. 多阶段 Dockerfile，运行阶段只复制 venv。
2. 非 root 用户 `etl`，数据目录权限正确。
3. Compose 增加 `init`、`api`、`collector`、`scheduler`。
4. `env_file` 可选，兼容 Compose 2.24+。
5. API 默认绑定 `127.0.0.1`。
6. 本地验证：

```bash
docker compose config
docker compose up --build -d
curl http://127.0.0.1:8000/health
docker compose down
```

本机无 Docker 时，记录“未本地验证”，由 CI 或人类主机验证。

**门禁**

- `docker compose config` 通过。
- CI Docker job 启动 API 并访问 `/health`。
- 数据卷持久化。
- `.env` 不进入镜像。

---

### T8 可选 LLM 摘要

**目标**：默认抽取式，LLM 开关与回退，密钥不泄漏。

**文件**

- 修改 `chronicle/timeline/summarize.py`、`chronicle/config.py`、`apps/api/main.py`
- 新增 `tests/test_llm_summary.py`

**步骤**

1. 实现 `summarize_event()`，开关关闭或无密钥直接回退。
2. 实现 OpenAI 兼容请求，超时与输入截断。
3. 捕获 401、429、5xx、超时、空响应，回退。
4. 写 mock 测试，断言日志不含密钥。
5. 运行：

```bash
pytest -q tests/test_llm_summary.py
```

**门禁**

- 默认配置不发起 LLM 请求。
- 无密钥回退结果与抽取式一致。
- 密钥不出现在日志、响应、测试 fixture。

**优先级**：P1。若 T0 到 T7 时间不足，可延后，不阻塞 MVP。

---

### T9 CI 与开源模板

**目标**：CI 覆盖质量、测试、Docker、安全；GitHub 模板齐全。

**文件**

- 重写 `.github/workflows/ci.yml`
- 新增 Issue/PR 模板、`CODE_OF_CONDUCT.md`、`SECURITY.md`
- 修改 `CONTRIBUTING.md`
- 新增 `scripts/check_secrets.py`
- 删除上游 `publish.yml`、`publish-manual.yml`

**步骤**

1. quality job：ruff、black、mypy。
2. test job：3.11、3.12、3.13 + Windows/macOS 3.12。
3. docker job：build、compose config、启动 API、curl `/health`。
4. security job：pip-audit、`scripts/check_secrets.py`。
5. 写 Issue 模板：Bug、功能、采集器请求。
6. 写 PR 模板：摘要、测试、合规、密钥检查。
7. 本地运行等价命令。

**门禁**

- 本地 ruff/black/mypy/pytest 通过。
- YAML 语法正确。
- 密钥扫描通过。
- CI 需人类推送后在 GitHub 上验证，标记为外部依赖。

---

### T10 README 与指南

**目标**：新人可按文档跑通，并按指南新增采集器。

**文件**

- 重写 `README.md`
- 新增 `docs/collector-guide.md`、`docs/compliance.md`
- 修改 `docs/technical-design.md`（如有实现偏差）

**步骤**

1. 写项目定位、英文一句话简介、特性。
2. 写架构图与数据流。
3. 写本地与 Docker 快速开始。
4. 写配置表与 `.env.example` 对照。
5. 写 API curl 与 JSON 示例。
6. 写采集器扩展指南。
7. 写合规说明与已知限制。
8. 写测试、CI、项目结构、贡献、License、上游致谢。

**门禁**

- 从零按 README 可安装、启动、访问 `/docs`。
- API 示例与实际响应一致。
- 采集器指南包含完整代码与测试示例。
- 合规说明明确 robots、限频、隐私、免责声明。

---

### T11 上架检查与最终报告

**目标**：DoD 全表核对，密钥体检，文件齐全，生成最终报告，确认 tag。

**文件**

- 新增 `docs/final-report.md`
- 修改 `CHANGELOG.md`、`.gitignore`
- 视情况修改 `pyproject.toml`、`README.md`

**步骤**

1. 运行完整测试：

```bash
ruff check chronicle apps collectors tests
black --check chronicle apps collectors tests
mypy chronicle apps collectors
pytest -q
```

2. 运行密钥与大文件检查：

```bash
python scripts/check_secrets.py
```

3. 检查文件齐全：

```text
README.md
LICENSE
CONTRIBUTING.md
CODE_OF_CONDUCT.md
SECURITY.md
.gitignore
.env.example
.github/workflows/ci.yml
.github/ISSUE_TEMPLATE/*
.github/PULL_REQUEST_TEMPLATE.md
```

4. 检查没有 `.env`、`*.db`、模型缓存、覆盖率 HTML、`.baseline/` 被跟踪。
5. 写最终报告：变更清单、测试结果、验收对照表、未完成项、风险、后续路线。
6. 人类确认后打 tag：

```bash
git tag -a v0.1.0 -m "EventTimelineEngine MVP v0.1.0"
```

7. 人类推送：

```bash
git push origin main
git push origin v0.1.0
```

**门禁**

- DoD-1 到 DoD-9 均有证据或明确外部依赖说明。
- 没有伪造的测试结果或网络数据。
- 没有密钥、`.env`、大文件。
- 最终报告与 README 一致。

---

## 4. 文件变更总览

### 4.1 新增

```text
collectors/
  __init__.py
  base.py
  errors.py
  registry.py
  rss.py
  baidu.py
  weibo.py
  runner.py
tests/collectors/
  conftest.py
  test_base.py
  test_registry.py
  test_rss.py
  test_baidu.py
  test_weibo.py
  fixtures/rss_rss2.xml
  fixtures/rss_atom.xml
  fixtures/baidu_hot.json
  fixtures/weibo_hot.json
tests/test_collector_runner.py
tests/test_multisource_pipeline.py
tests/test_sources_api.py
tests/test_llm_summary.py
docs/requirements.md
docs/technical-design.md
docs/implementation-plan.md
docs/collector-guide.md
docs/compliance.md
docs/final-report.md
scripts/check_secrets.py
.github/ISSUE_TEMPLATE/bug_report.yml
.github/ISSUE_TEMPLATE/feature_request.yml
.github/ISSUE_TEMPLATE/collector_request.yml
.github/ISSUE_TEMPLATE/config.yml
.github/PULL_REQUEST_TEMPLATE.md
CODE_OF_CONDUCT.md
SECURITY.md
CHANGELOG.md
```

### 4.2 修改

```text
README.md
LICENSE
pyproject.toml
requirements.txt
.env.example
Dockerfile
docker-compose.yml
.gitignore
.dockerignore
CONTRIBUTING.md
AGENTS.md
chronicle/__init__.py
chronicle/config.py
chronicle/storage/db.py
chronicle/cluster/pipeline.py
chronicle/cluster/algos.py
chronicle/nlp/embedding.py
chronicle/timeline/summarize.py
apps/api/main.py
apps/collector/run.py
tests/conftest.py
tests/test_api.py
tests/test_db.py
tests/test_release_regressions.py
tests/test_algos.py
tests/test_embedding.py
.github/workflows/ci.yml
```

### 4.3 删除

```text
.github/workflows/publish.yml
.github/workflows/publish-manual.yml
Cropped Koala.png
PUBLISH.md
```

---

## 5. 提交序列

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

规则：

- 一个任务一个 commit。
- 不把多个任务压成一个巨型 commit。
- 提交前运行该任务相关测试。
- 提交信息使用英文 Conventional Commits。
- 不提交 `.env`、数据库、模型缓存、覆盖率产物。

---

## 6. 测试矩阵

| 层级 | 命令 | 门禁 |
| --- | --- | --- |
| 格式 | `ruff check chronicle apps collectors tests` | 通过 |
| 格式 | `black --check chronicle apps collectors tests` | 通过 |
| 类型 | `mypy chronicle apps collectors` | 通过 |
| 单元 | `pytest -q tests/collectors` | 通过 |
| 集成 | `pytest -q tests/test_collector_runner.py tests/test_multisource_pipeline.py` | 通过 |
| API | `pytest -q tests/test_api.py tests/test_sources_api.py` | 通过 |
| 全量 | `pytest -q` | 通过 |
| 实时 | `pytest -q -m live` | 可选，不作为门禁 |
| Docker | `docker compose config` + CI docker job | 通过或外部验证 |
| 安全 | `python scripts/check_secrets.py` + `pip-audit` | 通过 |

---

## 7. 阶段报告模板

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

---

## 8. 验收检查清单

### 8.1 功能

- [ ] `docker compose up` 启动 API、采集器、调度器（外部验证）
- [x] `GET /health` 返回服务与数据库状态
- [x] `GET /sources` 返回采集器与最近状态
- [x] 2 个 RSS + 1 个热搜 fixture 能采集入库
- [x] `GET /events` 至少一个事件簇
- [x] `GET /events/{id}/timeline` 按时间升序
- [x] 多源同一事件进入同一簇
- [x] 近重复文档保留在时间线

### 8.2 测试与质量

- [x] 原有 Chronicle 测试通过
- [x] 新增采集器 mock 测试通过
- [x] ruff 通过
- [x] black 通过
- [x] mypy 通过
- [x] CI 配置完整
- [ ] CI 在 GitHub Actions 通过（外部依赖）

### 8.3 开源与安全

- [x] README 完整
- [x] LICENSE 保留上游版权
- [x] CONTRIBUTING 完整
- [x] CODE_OF_CONDUCT 存在
- [x] SECURITY 存在
- [x] Issue/PR 模板存在
- [x] `.env.example` 存在
- [x] `.gitignore` 忽略 `.env`、数据库、缓存
- [x] 无密钥
- [x] 无大文件
- [x] 无 `.env` 被跟踪

### 8.4 交付

- [x] 最终报告完成
- [x] 验收对照表完成
- [x] 未完成项与风险列出
- [ ] 人类确认后打 `v0.1.0` tag

---

## 9. 当前下一步

1. T0 到 T11 已完成：153 passed，覆盖率 80%，基线 commit `3f6a901`。
2. 在 Docker 主机执行 `docker compose up --build`，验证 `/health`、`/events` 与数据卷。
3. 推送 `main` 到 GitHub，确认 Actions 全绿；如实际 owner 不同，先更新 README、pyproject 与 Issue 模板中的 URL。
4. 验收通过后由人类确认并推送 `v0.1.0` tag。
