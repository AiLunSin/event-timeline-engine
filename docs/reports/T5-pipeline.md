# T5 阶段报告：流水线接入

## 1. 结论

T5 完成。新采集器输出进入原有去重、聚类、时间线流水线；SQLite 升级到 schema v4；新增 runner 与采集状态持久化；近重复文档映射到代表文档簇；中文文本使用 CJK token 与字符 n-gram。

| 项目 | 结果 |
| --- | --- |
| 全量测试 | 142 passed, 67 warnings |
| 覆盖率 | 79% |
| schema | v4 |
| 新增测试 | runner 9、多源流水线 2、CJK 与 embedding 4 |
| 原有测试 | 全部保留并通过 |

## 2. 文件

- 修改 `chronicle/storage/db.py`
- 修改 `chronicle/cluster/pipeline.py`
- 修改 `chronicle/cluster/algos.py`
- 修改 `chronicle/nlp/embedding.py`
- 修改 `chronicle/config.py`
- 新增 `collectors/runner.py`
- 新增 `apps/collector/service.py`
- 修改 `collectors/__init__.py`
- 修改 `pyproject.toml`
- 修改 `tests/conftest.py`
- 修改 `tests/test_db.py`
- 新增 `tests/test_collector_runner.py`
- 新增 `tests/test_multisource_pipeline.py`
- 修改 `tests/test_algos.py`
- 修改 `tests/test_embedding.py`

## 3. 存储

### schema v4

新增：

- `docs.raw_meta TEXT`
- `source_runs` 表，字段包括 source、status、开始/结束/成功时间、抓取数、入库数、耗时、warnings、error、连续失败数。

迁移：

- `SCHEMA_VERSION` 从 3 升到 4。
- `_migrate_to_v4` 在事务内添加列并建表。
- 旧数据库升级保留文档、向量与聚类数据。
- `insert_doc` 序列化 `raw_meta`，但只在 title/text 变化时清除向量与聚类，避免热搜排名变化触发重复计算。

### source_runs 方法

- `upsert_source_run`
- `get_source_runs`
- `get_source_run`
- warnings 以 JSON 数组存储，读取时容错解析。

## 4. Runner

- 按 priority 排序：热点源 10，RSS 20。
- 按 `min_interval` 判断是否到期。
- 连续失败达到阈值后进入冷却，冷却期间不覆盖最后一次状态。
- 单采集器异常不影响后续采集器。
- runner 级超时使用线程 future，超时记录 error。
- 采集器返回的文档统一通过 `RawDocument.to_doc_row` 入库。
- 批次内按 `(source, external_id)` 去重。
- 写入 `raw_meta.collector` 区分 `rss` 采集器下的不同 feed。
- 状态：ok、partial、error、blocked；无文档但有 warnings 记为 error。

采集入口：

- `chronicle-collector` 指向 `apps.collector.service:main`，运行新的多源 runner。
- `chronicle-collector-hn` 保留原 Hacker News 采集器入口，避免删除基线能力。
- `apps/collector/run.py` 未删除。

## 5. 去重与多源时间线

原流程只保留代表文档，近重复文档被清空 assignments，导致多源时间线缺文档。现改为：

1. `deduplicate` 返回每个文档的代表下标。
2. 按代表分组，只有代表参与嵌入与聚类。
3. 每个代表所在簇生成事件 ID。
4. 代表的所有重复文档映射到同一簇与分数。
5. `replace_assignments` 仍清理整批旧 assignments。

效果：

- 计算量与基线一致。
- 多源近重复报道保留在时间线。
- 事件 ID 仍只由代表文档 ID 生成，语义未改。

## 6. CJK 适配

- `is_cjk_heavy`：CJK 字符占比 >= 20% 视为中文为主。
- `tokenize_for_minhash`：英文按空格分词，中文按字符 3-gram。
- TF-IDF：语料含中文时使用 `char_wb` 2 到 4 gram，否则保持原英文分词。
- MinHash、HDBSCAN、层次回退算法本身未替换。
- 英文原有测试全部通过。

## 7. 测试

```powershell
python -m pytest -q
```

结果：142 passed, 67 warnings。

关键覆盖：

- schema v3 到 v4 迁移。
- `raw_meta` 写入与读取。
- source_runs upsert。
- runner 优先级、到期、失败隔离、partial、blocked、冷却、超时、重复入库。
- 多源 fixture 形成包含 2 个以上来源的簇。
- 重复文档映射到代表簇且保留在时间线。
- 中文近重复标题去重与相似度高于无关文本。

## 8. 偏差与风险

1. runner 超时无法安全强杀线程；依赖采集器内部 HTTP 超时，线程可能短暂残留。
2. `source_runs` 只保留最近一次状态，不保留历史；日志保留历史。
3. 事件 ID 仍随簇成员变化，未引入稳定事件表。
4. 多源聚类测试关闭 HDBSCAN，走层次回退，以避免小样本下的平台差异；HDBSCAN 路径仍由原有测试覆盖。
5. 百度热搜内容只有标题与排名，中文语义聚类质量受输入长度限制。

## 9. 下一步

T6：`/health` 数据库状态、`/sources` 采集器状态、timeline `raw_meta`，并补 API 测试。
