# T2/T3 阶段报告：采集器接口、注册表与 RSS

## 1. 结论

T2 与 T3 完成。采集器接口、注册表和 RSS/Atom 采集器已实现，全部测试通过。

| 项目 | 结果 |
| --- | --- |
| T2 测试 | 25 passed |
| T3 测试 | 10 passed |
| 全量测试 | 106 passed, 67 warnings |
| 覆盖率 | 76%（含 collectors） |
| 新增依赖 | `feedparser`、`lxml-html-clean` |

## 2. T2 变更

### 文件

- 新增 `collectors/__init__.py`
- 新增 `collectors/base.py`
- 新增 `collectors/errors.py`
- 新增 `collectors/registry.py`
- 新增 `tests/collectors/__init__.py`
- 新增 `tests/collectors/conftest.py`
- 新增 `tests/collectors/test_base.py`
- 新增 `tests/collectors/test_registry.py`
- 修改 `chronicle/config.py`
- 修改 `pyproject.toml`、`requirements.txt`、`chronicle/__init__.py`

### 行为

- `RawDocument` 校验标题、URL、来源、UTC 时间与 JSON 可序列化的 `raw_meta`。
- URL 规范化去除 tracking 参数、fragment、默认端口，并排序 query。
- `external_id` 可由来源与规范化 URL 稳定派生。
- `BaseCollector` 约定同步 `fetch()`、配置级 `health_check()`、warnings 与启用状态。
- `CollectorRegistry` 支持注册、按 priority 排序、仅构建启用项。
- 核心 `chronicle/*` 不导入具体采集器。
- 项目发行名改为 `event-timeline-engine`，版本 0.1.0，Python 3.11+，包发现包含 `collectors*`。

### 测试

```powershell
python -m pytest -q tests\collectors\test_base.py tests\collectors\test_registry.py
```

结果：25 passed。

## 3. T3 变更

### 文件

- 新增 `collectors/rss.py`
- 新增 `tests/collectors/test_rss.py`
- 新增 `tests/collectors/fixtures/rss_rss2.xml`
- 新增 `tests/collectors/fixtures/rss_atom.xml`

### 行为

- 支持多个 RSS/Atom feed，逐个独立抓取。
- 单 feed 失败只记录 warning，不影响其他 feed。
- 429、5xx、超时重试；4xx 不重试。
- 支持 `Retry-After`，否则指数退避。
- 可选抓取原文全文，受超时、最小正文长度和最大字符数限制。
- 单条解析失败跳过并记录，不影响同 feed 其他条目。
- 批次内按 `(source, external_id)` 去重。
- 所有 feed 失败时抛 `CollectorError`，由 runner 记录为 error。

### 测试

```powershell
python -m pytest -q tests\collectors\test_rss.py
```

结果：10 passed。

覆盖：

- RSS 2.0 与 Atom 解析。
- 单 feed 500 隔离。
- 全部失败抛错。
- 429 重试。
- 4xx 不重试。
- 超时重试与隔离。
- 全文开关。
- 全文提取。
- 禁用与空 feed 配置。

## 4. 环境问题与修复

1. `feedparser` 依赖 `sgmllib`，`sgmllib3k` 没有 wheel。测试环境从源码包提取 `sgmllib.py`。
2. `lxml>=6` 移除了 `lxml.html.clean`，`readability-lxml 0.8.1` 需要它。已把 `lxml-html-clean` 加入运行依赖，并在本地安装。
3. 本机依赖来自 HTTP 镜像与手工 wheel，CI 仍需标准 `pip install` 验证。

## 5. 偏差

- `RSSCollector.fetch()` 为同步接口，符合需求单；runner 在 T5 统一调度。
- 全文抓取默认开启，但只有正文短于 `rss_fulltext_min_chars` 时才请求原文，避免每条都抓。
- 当前 RSS 条目没有语言检测；中文分词适配在 T5 处理。

## 6. 下一步

T4：百度热搜采集器与微博实验性适配器，含限频、robots、fixture 测试。
