# T7 阶段报告：Docker 与配置

## 1. 结论

T7 完成。Dockerfile 改为多阶段构建，Compose 增加一次性 init 服务，`.env.example` 覆盖全部采集、聚类、摘要与 LLM 配置。

| 项目 | 结果 |
| --- | --- |
| Compose YAML 解析 | 通过 |
| `.env.example` 加载 | 通过，2 个 RSS feed、百度热搜启用、TF-IDF、LLM 关闭 |
| 全量测试 | 147 passed |
| Docker 实际启动 | 未验证，本机无 Docker CLI |

## 2. 文件

- 修改 `Dockerfile`
- 修改 `docker-compose.yml`
- 修改 `.env.example`
- 修改 `.dockerignore`
- 修改 `.gitignore`
- 修改 `chronicle/config.py`（补充 LLM 配置字段）

## 3. Dockerfile

- 两阶段：builder 安装编译工具并创建 `/opt/venv`，runtime 只复制 venv。
- 运行阶段不包含源码、测试与模型文件。
- 非 root 用户 `etl`。
- 数据目录 `/app/data` 归属 `etl`。
- 默认 `CHRONICLE_DB_PATH=/app/data/chronicle.db`。
- 不在 Dockerfile 声明全局 HEALTHCHECK，避免 collector/scheduler 被 HTTP 探针误判。
- 默认不安装 `[embeddings]`，不下载 Sentence-Transformers 模型。

## 4. docker-compose.yml

服务：

| 服务 | 作用 |
| --- | --- |
| `init` | 一次性执行 schema 迁移，成功后退出 |
| `api` | `chronicle-api`，绑定 `127.0.0.1:8000`，带健康检查 |
| `collector` | `chronicle-collector`，运行多源 runner |
| `scheduler` | `chronicle-scheduler`，周期聚类 |

- 共享命名卷 `chronicle-data`。
- 其他服务依赖 `init` 成功完成。
- `env_file` 使用 Compose 2.24+ 的可选语法，没有 `.env` 也能启动。
- API 默认只绑定本机，不直接暴露公网。
- API 健康检查使用 Python 标准库，不安装 curl。

## 5. 配置

`.env.example` 覆盖：

- 应用与 API。
- SQLite 路径。
- collector 通用间隔、超时、失败冷却。
- RSS 多源、重试、全文、限频、UA。
- 百度热搜开关、条数、超时、重试、限频。
- 微博实验性开关与参数。
- 聚类、去重、嵌入。
- 抽取式摘要。
- 可选 OpenAI 兼容 LLM。
- 日志。

示例 RSS 使用 `36kr` 与 `sspai`，仅作演示；实际可用性取决于站点策略。`CHRONICLE_LLM_API_KEY` 为空，禁止提交真实密钥。

## 6. 验证

```powershell
python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"
python -c "from chronicle.config import Settings; s=Settings(_env_file='.env.example'); print(len(s.rss_feeds))"
```

结果：

- Compose YAML 解析通过。
- `.env.example` 加载通过：2 个 RSS feed、百度热搜启用、TF-IDF、LLM 关闭。
- 全量测试 147 passed。

未执行：

- `docker compose config`：本机无 Docker CLI。
- `docker compose up --build`：本机无 Docker CLI。
- 镜像构建：留给 CI 或人类 Docker 主机。

## 7. 风险

1. Compose `env_file.required` 需要 Compose 2.24+；旧版本需要改为普通 `env_file: .env` 并先复制 `.env`。
2. Docker 构建未在本机验证，CI 首次构建可能暴露系统依赖或 wheel 可用性问题。
3. API 无鉴权，默认绑定 127.0.0.1 是必要的安全边界。
4. `.env.example` 中的 RSS 示例可能被目标站点限流或改版，README 会提示替换。

## 8. 下一步

T8：可选 LLM 摘要，环境变量开关、无密钥回退、mock 测试与密钥日志检查。
