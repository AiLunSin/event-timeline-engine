# T0 阶段报告：基线导入与验证

## 1. 结论

T0 完成。Chronicle 0.2.0 基线已导入工作区，原有测试全部通过，离线 demo 产生 3 个事件、12 篇文档。

| 项目 | 结果 |
| --- | --- |
| 基线来源 | `https://github.com/dukeblue1994-glitch/chronicle` |
| 基线版本 | `chronicle-events` 0.2.0 |
| main tree | `3ff37b2a597d865dff027dc019f77d08ac78911e` |
| License | MIT，Copyright (c) 2025 Nick Anderson |
| 获取方式 | 降级路径 B：Agent 通过 GitHub raw 镜像逐文件重建 |
| 基线 commit | `3f6a901 chore: import Chronicle 0.2.0 baseline` |
| 默认分支 | `main` |
| Python | 3.13.9 |
| 原测试结果 | 71 passed, 1 warning, 0 skipped |
| demo 结果 | 12 documents, 3 events, schema version 3 |

## 2. 导入范围

共导入 35 个源码/元数据文件与 8 个测试文件：

- `chronicle/` 核心包：配置、日志、工具、CLI、MinHash/HDBSCAN、嵌入、SQLite、摘要。
- `apps/`：FastAPI、Hacker News 采集器、聚类调度器。
- `tests/`：8 个原有测试文件，全部保留。
- 根目录：`pyproject.toml`、`requirements.txt`、`README.md`、`LICENSE`、`CONTRIBUTING.md`、`CHANGELOG.md`、`AGENTS.md`、`MANIFEST.in`、`.env.example`、`.gitignore`、`.dockerignore`、`Dockerfile`、`docker-compose.yml`、`.github/workflows/ci.yml`。
- 新增 `.gitattributes`：统一 LF 行尾。

未导入：

- `Cropped Koala.png`：上游未使用图片，计划删除。
- `PUBLISH.md`：上游 PyPI 发布指南，不适用。
- `.github/workflows/publish.yml`、`publish-manual.yml`：上游自动发布流程，避免误发到 `chronicle-events`。

## 3. 执行记录

### 3.1 基线获取

工作区初始为空 Git 仓库，人类克隆未执行。Agent 使用 `web_fetch` 通过 GitHub raw 镜像获取文件，按路径写入，保留原始文本与 MIT 声明。该方式不保留上游逐条提交历史。

### 3.2 依赖安装

本机 shell 出站 HTTPS 不可用，`pip` 无法正常解析下载。使用阿里云 HTTP 镜像构建本地 wheelhouse，并解压到 `.deps` 供测试使用。关键版本：

- fastapi 0.115.6
- starlette 0.41.3
- pydantic 2.10.3
- httpx 0.28.1
- pytest 8.3.4
- scikit-learn 1.6.1
- hdbscan 0.8.44
- datasketch 1.6.5
- lxml 5.3.0

`hdbscan 0.8.40` 没有 Python 3.13 Windows wheel，改用 0.8.44。`feedparser` 的可选依赖 `sgmllib3k` 无 wheel，但基线测试不涉及 feedparser。

`.deps`、`.wheelhouse`、`.tmp` 均通过 `.git/info/exclude` 排除，不进入版本控制。

### 3.3 测试命令

```powershell
$env:PYTHONPATH=(Resolve-Path .deps).Path
$env:CHRONICLE_EMBEDDING_BACKEND='tfidf'
$env:CHRONICLE_LOG_LEVEL='ERROR'
python -m pytest -q -p no:cacheprovider --basetemp=.tmp\pytest-base-3
```

结果：

```text
71 passed, 1 warning in 3.35s
```

唯一 warning 是 `starlette/testclient.py` 的 `anyio.abc.BlockingPortal` 弃用提示，不影响测试结果。

### 3.4 demo 命令

```powershell
$env:PYTHONPATH=(Resolve-Path .deps).Path
$env:CHRONICLE_EMBEDDING_BACKEND='tfidf'
python -m chronicle.cli demo --db data\baseline-demo.db
```

结果：

```json
{
  "documents": 12,
  "first_seen": 1790899200,
  "last_seen": 1790910000,
  "events": 3,
  "clustered_documents": 12,
  "sources": {"demo": 12},
  "schema_version": 3
}
```

## 4. 门禁核对

| 门禁 | 结果 |
| --- | --- |
| 原有测试通过 | 71 passed |
| 无测试删除 | 8 个原有测试文件全部保留 |
| demo 产生 3 个事件、12 篇文档 | 符合 |
| 分支为 main | 符合 |
| 提交信息符合 Conventional Commits | `chore: import Chronicle 0.2.0 baseline` |
| 无密钥、无 .env、无数据库进入提交 | 符合，临时依赖已排除 |

## 5. 偏差与风险

1. 无上游逐条提交历史。README、LICENSE 与源码保留，但 Git 历史只有导入 commit。
2. 本地依赖不是通过 `pip install -e ".[dev]"` 安装，CI 仍需用标准安装方式验证。
3. 本机无 Docker，DoD-1 需 CI 或人类主机验证。
4. 本机 shell HTTPS 不可用，实时采集只能依赖 fixture/mock；CI 可做真实依赖安装。
5. `hdbscan` 版本为 0.8.44，符合 `>=0.8.38,<1.0.0` 约束。

## 6. 下一步

进入 T2：实现 `RawDocument`、`BaseCollector`、`CollectorRegistry` 与单元测试。T2 不修改核心聚类算法。
