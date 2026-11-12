# T4 阶段报告：中文热搜采集器

## 1. 结论

T4 完成。百度热搜采集器默认可配置启用，微博热搜作为默认关闭的实验性适配器实现。限频、robots、超时、重试、JSON 容错与降级均有测试。

| 项目 | 结果 |
| --- | --- |
| 新增采集器 | `baidu_hot`（默认启用）、`weibo_hot`（默认关闭、实验性） |
| 新增测试 | 17 passed（robots 6、Baidu 8、Weibo 3） |
| 全量测试 | 124 passed, 67 warnings |
| 覆盖率 | 78% |
| 实时探测 | 百度 200 JSON；微博 403；知乎 401 |

## 2. 文件

- 新增 `collectors/baidu.py`
- 新增 `collectors/weibo.py`
- 新增 `collectors/http.py`
- 新增 `collectors/robots.py`
- 新增 `tests/collectors/test_baidu.py`
- 新增 `tests/collectors/test_weibo.py`
- 新增 `tests/collectors/test_robots.py`
- 新增 `tests/collectors/fixtures/baidu_hot.json`
- 新增 `tests/collectors/fixtures/weibo_hot.json`
- 修改 `chronicle/config.py`
- 修改 `tests/collectors/test_registry.py`

## 3. 实现行为

### 百度热搜

- 默认 `CHRONICLE_BAIDU_HOT_ENABLED=true`。
- 请求 `https://top.baidu.com/api/board?platform=wise&tab=realtime`。
- 递归查找含 `word` 的字典，不依赖固定数组下标。
- 提取标题、链接、排名、标签、hotTag。
- 缺链接时生成百度搜索 URL。
- `external_id` 由标题与 UTC 日期桶生成，同一天稳定。
- 默认最小间隔 300 秒；未到间隔时不发请求，记录 warning。
- robots.txt 禁止时不请求 API，抛 `RobotsDeniedError`，由 runner 记录 `blocked`。
- robots.txt 不可用时记录 warning 并允许本次请求。
- 429/5xx/超时重试，4xx 不重试。
- 非 JSON、条目字段异常时降级并记录 warning。

### 微博热搜（实验性）

- 默认 `CHRONICLE_WEIBO_HOT_ENABLED=false`。
- `experimental=true`，默认配置下不产生任何网络请求。
- 启用后仍先检查 robots.txt；当前 weibo.com 对通用 UA 禁止，因此预计返回 `blocked`。
- 解析器与 fixture 保留，便于替换为官方 API 或授权数据源。
- 不发送 Cookie，不绕过登录或验证码。

### robots 与 HTTP

- `RobotsPolicy` 按 origin 缓存 robots 结果。
- 404 允许；401/403 拒绝；5xx/网络错误允许并记录 `last_error`。
- `get_with_retries` 支持 429、5xx、超时重试和 `Retry-After`。

## 4. 测试

```powershell
python -m pytest -q tests\collectors\test_robots.py tests\collectors\test_baidu.py tests\collectors\test_weibo.py
```

结果：17 passed。

全量：

```powershell
python -m pytest -q
```

结果：124 passed, 67 warnings。warning 主要来自 feedparser/bs4 的上游弃用提示。

## 5. 偏差与风险

1. 原始需求写“微博或知乎”，当前两者公开接口与 robots 均不适合作为默认源。经确认改用百度热搜，微博保留为默认关闭的实验性适配器。
2. 百度接口无官方稳定性承诺，字段可能变化；解析器已做递归与容错，但长期仍需监控。
3. 百度热搜只提供关键词与链接，不提供正文；内容字段为标题与排名说明，事件聚类主要依赖标题。
4. 微博适配器启用后大概率被 robots 拒绝，这是预期行为，不视为缺陷。
5. 本机无法做实时冒烟测试；测试全部使用 fixture 与 mock。

## 6. 下一步

T5：CollectorRunner、schema v4、`/sources` 状态持久化、重复文档映射、CJK 适配与多源成簇测试。
