# T8 阶段报告：可选 LLM 摘要

## 1. 结论

T8 完成。默认使用抽取式摘要；启用 `CHRONICLE_LLM_ENABLED=true` 且提供密钥时，调用 OpenAI 兼容的 `/chat/completions`。无密钥、开关关闭、401、500、超时、空响应均自动回退，密钥不进入日志。

| 项目 | 结果 |
| --- | --- |
| 新增测试 | 6 passed |
| 相关测试 | 18 passed（含原 summarize 与 API） |
| 全量测试 | 153 passed, 67 warnings |
| 覆盖率 | 80% |
| 默认外部请求 | 无 |

## 2. 文件

- 修改 `chronicle/timeline/summarize.py`
- 修改 `apps/api/main.py`
- 新增 `tests/test_llm_summary.py`

`chronicle/config.py` 的 LLM 字段已在 T7 提交。

## 3. 行为

- `summarize_event(docs, max_sentences, client=None)`：
  - 先计算抽取式摘要。
  - 开关关闭或无密钥时直接返回抽取式结果。
  - 否则调用 `_summarize_with_llm`。
  - 任意异常回退到抽取式摘要，并记录异常类型。
- 请求：
  - `POST {CHRONICLE_LLM_BASE_URL}/chat/completions`
  - 模型来自 `CHRONICLE_LLM_MODEL`
  - `Authorization: Bearer <key>`
  - 输入按 `CHRONICLE_LLM_MAX_INPUT_CHARS` 截断
  - 超时来自 `CHRONICLE_LLM_TIMEOUT`
- 响应解析 `choices[0].message.content`；空内容视为失败。
- API 的 `/events` 与 `/events/{id}` 改为调用 `summarize_event`。
- 测试可注入带 `MockTransport` 的 `httpx.Client`，不访问网络。

## 4. 安全

- 密钥只从环境变量读取，`.env.example` 中为空。
- 日志只记录异常类型，不记录请求头或密钥。
- 测试 `caplog` 断言 `sk-test-secret` 不出现在日志。
- CI 密钥扫描在 T9/T11 覆盖。

## 5. 测试

```powershell
python -m pytest -q tests\test_llm_summary.py tests\test_summarize.py tests\test_api.py
```

结果：18 passed。

覆盖：

- 成功返回 LLM 文本。
- 开关关闭不请求。
- 无密钥不请求。
- 401 回退且日志不含密钥。
- 超时回退。
- 空响应回退。

## 6. 风险

1. LLM 摘要会增加 API 延迟；默认关闭，启用者需自行承担。
2. 兼容端点差异可能导致 400/422；当前按失败回退处理，不阻塞事件与时间线。
3. 输入截断可能丢失长文细节；抽取式摘要仍作为兜底。
4. 未实现流式响应与缓存；MVP 不需要。

## 7. 下一步

T9/T10：CI、Issue/PR 模板、README、采集器扩展指南、合规说明。
