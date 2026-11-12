# 贡献指南

感谢你考虑为 EventTimelineEngine 贡献代码。本项目基于 Chronicle 0.2.0 的 MIT 代码，核心目标是保持去重、聚类、时间线内核稳定，同时让采集器易于扩展。

## 开发环境

- Python 3.11+
- Git
- 可选：Docker 与 Docker Compose 2.24+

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

## 本地运行

在三个终端中分别运行：

```bash
chronicle-api
chronicle-collector
chronicle-scheduler
```

API 默认监听 `http://127.0.0.1:8000`，交互文档在 `/docs`。首次运行会创建 SQLite 数据库并执行 schema 迁移。

## 测试与质量

```bash
ruff check chronicle apps collectors tests scripts
black --check chronicle apps collectors tests scripts
mypy chronicle apps collectors scripts
pytest -q
```

要求：

- 新功能附带测试。
- 采集器测试使用 fixture 与 `httpx.MockTransport`，不访问真实网络。
- 不删除原有测试。需要跳过的测试必须说明原因。
- 测试默认设置 `CHRONICLE_EMBEDDING_BACKEND=tfidf`，避免下载模型。

## 新增采集器

1. 在 `collectors/` 新建模块，继承 `BaseCollector`。
2. 设置 `source_name`、`kind`、`priority`、`min_interval`。
3. 实现 `fetch()`，返回 `list[RawDocument]`。
4. 采集器只取数与标准化，不写数据库、不做聚类。
5. 设置稳定 `external_id`；缺省时由规范化 URL 派生。
6. 单条失败记录 warning，单源失败抛 `CollectorError`，robots 禁止抛 `RobotsDeniedError`。
7. 在 `collectors/registry.py` 注册，并在 `chronicle/config.py` 增加开关。
8. 添加 fixture、mock 测试与文档。
9. 新平台必须尊重 robots.txt、登录与验证码限制，使用低频率和真实 User-Agent。

完整示例见 [`docs/collector-guide.md`](docs/collector-guide.md)。

## 提交规范

使用 Conventional Commits：

```text
feat: add RSS collector
fix: handle timeout in runner
docs: add collector guide
test: cover duplicate mapping
build: update Dockerfile
ci: add security job
chore: prepare v0.1.0
```

一个提交只做一件事。提交前运行相关测试与格式检查。

## Pull Request 检查清单

- [ ] 变更范围清晰，未修改无关文件。
- [ ] 新行为有测试或 fixture。
- [ ] 原有测试通过。
- [ ] 没有提交 `.env`、密钥、Cookie、数据库或大文件。
- [ ] 采集器遵守 robots、限频与隐私要求。
- [ ] 配置或 API 变更已更新 README 与 `.env.example`。
- [ ] 没有使用 em dash 字符（项目约定）。

## 安全问题

不要在公开 issue 中提交密钥、Cookie 或漏洞细节。请按 [`SECURITY.md`](SECURITY.md) 的方式私下报告。

## 行为准则

参与本项目即表示同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
