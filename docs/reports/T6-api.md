# T6 阶段报告：API 增强

## 1. 结论

T6 完成。`/health` 返回数据库状态，`/sources` 返回采集器与最近运行状态，时间线文档包含 `raw_meta`。原有事件 API 行为保持不变。

| 项目 | 结果 |
| --- | --- |
| 新增 API 测试 | 5 passed |
| API 相关测试 | 11 passed |
| 全量测试 | 147 passed, 67 warnings |
| 覆盖率 | 80% |

## 2. 文件

- 修改 `apps/api/main.py`
- 修改 `chronicle/storage/db.py`
- 新增 `tests/test_sources_api.py`

## 3. API 行为

### `/health`

```json
{
  "ok": true,
  "status": "ok",
  "version": "0.1.0",
  "database": {"ok": true, "schema_version": 4}
}
```

数据库不可用时返回 HTTP 200，`ok=false`、`status=degraded`、`database.ok=false`。`/ready` 仍返回 503，供就绪探针使用。

### `/sources`

返回全部注册采集器，按 priority 排序：

- `baidu_hot`：默认启用。
- `weibo_hot`：默认关闭，`experimental=true`。
- `rss`：无 feeds 时 `enabled=false`。

每个采集器包含 `health` 与 `last_run`。`last_run` 来自 `source_runs`，无记录时为 null。`last_run` 包含状态、开始/结束/成功时间、抓取数、入库数、耗时、warnings、error、连续失败数。

`/sources` 不发起网络请求。数据库读取失败时返回采集器列表，`last_run` 为 null，并记录日志。

### `/events/{id}/timeline`

`EventDoc` 新增可选 `raw_meta`，数据库读取时解析 JSON；解析失败返回 null。原有字段与排序不变。

## 4. 测试

```powershell
python -m pytest -q tests\test_api.py tests\test_sources_api.py
```

结果：11 passed。

覆盖：

- `/health` 正常与数据库故障降级。
- `/sources` 默认注册项与启用状态。
- `/sources` 最近运行状态与 warnings。
- timeline `raw_meta`。
- 原有 `/events`、`/ready` 测试通过。

## 5. 风险

1. `/health` 每次请求都会连接数据库并执行一次查询；当前规模可接受。
2. `/sources` 每次请求构建 registry，构造采集器但不发网络请求；开销很小。
3. 时间线返回完整 `raw_meta`，未来若包含敏感字段需要在采集器层过滤；当前只保存公开榜单字段与 feed 元数据。
4. API 仍无鉴权，默认只应绑定 `127.0.0.1`。

## 6. 下一步

T7：Docker Compose、init 服务、`.env.example` 与本地启动说明。
