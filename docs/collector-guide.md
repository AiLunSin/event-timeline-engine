# 采集器扩展指南

本指南说明如何在不修改核心聚类代码的前提下新增一个平台采集器。

## 1. 设计边界

采集器负责：

- 发起 HTTP 请求。
- 解析平台响应。
- 把结果标准化为 `RawDocument`。
- 处理限频、超时、重试与单条解析失败。

采集器不负责：

- 写 SQLite。
- 去重、聚类、事件 ID。
- 修改全局 settings。
- 在 `health_check()` 中访问网络。

## 2. 定义采集器

在 `collectors/example.py` 新建：

```python
from __future__ import annotations

from collections.abc import Callable

import httpx

from chronicle.config import Settings
from collectors.base import BaseCollector, RawDocument


class ExampleCollector(BaseCollector):
    source_name = "example"
    kind = "other"
    priority = 50
    min_interval = 600
    description = "Example public list"

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        super().__init__(settings)
        self.enabled = settings.example_enabled
        self.url = settings.example_url
        self.limit = settings.example_limit
        self._client = client
        self._clock = clock
        self._last_fetch_at: float | None = None

    def health_check(self) -> bool:
        return self.enabled

    def fetch(self) -> list[RawDocument]:
        self.clear_warnings()
        if not self.enabled:
            return []

        client = self._client or httpx.Client(
            timeout=15,
            headers={"User-Agent": "EventTimelineEngine/0.1"},
        )
        owns_client = self._client is None
        try:
            response = client.get(self.url)
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise RuntimeError(f"example fetch failed: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        documents: list[RawDocument] = []
        for rank, item in enumerate(payload.get("items", [])[: self.limit], start=1):
            title = str(item.get("title") or "").strip()
            link = str(item.get("url") or "").strip()
            if not title or not link:
                self.add_warning(f"skipped invalid item at rank {rank}")
                continue
            documents.append(
                RawDocument(
                    title=title,
                    url=link,
                    content=str(item.get("summary") or ""),
                    source=self.source_name,
                    external_id=str(item.get("id") or "") or None,
                    raw_meta={"rank": rank},
                )
            )
        return documents
```

说明：

- `source_name` 必须与 registry 名称一致。
- `priority` 越小越先运行。热点源建议 10，RSS 建议 20，其他 50。
- `min_interval` 是采集器级限频，runner 还会按 `source_runs` 判断到期。
- `external_id` 是来源内稳定 ID。缺省时 `RawDocument` 会按规范化 URL 派生。
- `raw_meta` 必须是 JSON 可序列化。
- 单条失败用 `add_warning` 并继续；整体失败抛异常。
- robots 禁止时请抛 `RobotsDeniedError`，便于 runner 记录 `blocked`。

## 3. 注册与配置

在 `collectors/registry.py` 的 `build_default_registry()` 中注册：

```python
from collectors.example import ExampleCollector

registry.register("example", ExampleCollector)
```

在 `chronicle/config.py` 增加：

```python
example_enabled: bool = False
example_url: str = "https://example.com/public/list"
example_limit: int = Field(default=20, ge=1, le=100)
```

在 `.env.example` 增加：

```dotenv
CHRONICLE_EXAMPLE_ENABLED=false
CHRONICLE_EXAMPLE_URL=https://example.com/public/list
CHRONICLE_EXAMPLE_LIMIT=20
```

## 4. 添加测试

测试必须使用 fixture 或 `httpx.MockTransport`，不访问真实网络。

```python
import httpx

from chronicle.config import Settings
from collectors.example import ExampleCollector


def test_example_collector_parses_items() -> None:
    payload = {
        "items": [
            {"id": "1", "title": "Example item", "url": "https://example.com/1"},
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    settings = Settings(
        _env_file=None,
        example_enabled=True,
        example_url="https://example.com/public/list",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    documents = ExampleCollector(settings, client=client).fetch()

    assert len(documents) == 1
    assert documents[0].source == "example"
    assert documents[0].title == "Example item"
```

还应覆盖：

- 单条字段缺失时跳过。
- 429/5xx/超时降级。
- 限频时第二次不请求。
- robots 禁止时不请求 API。
- `raw_meta` 可序列化。

## 5. 合规检查

新增采集器前确认：

- 数据是公开的，不需要登录、Cookie 或验证码。
- robots.txt 允许目标路径。
- 请求频率合理，默认不低于 60 秒。
- User-Agent 真实标识项目，不伪装浏览器。
- 不采集个人信息、私信、用户画像。
- 不绕过付费墙、反爬或访问控制。
- 平台条款允许该用法，或已获得授权。

如果平台接口不稳定，标记为实验性并默认关闭，不阻塞 RSS 主流程。

## 6. Pull Request 清单

- [ ] 采集器只依赖 `BaseCollector` 和 `RawDocument`。
- [ ] 核心 `chronicle/cluster/*` 没有新增平台分支。
- [ ] 有 fixture 与 mock 测试。
- [ ] 有配置开关与 `.env.example`。
- [ ] 有 robots、限频、超时、失败降级。
- [ ] 文档说明了数据来源与已知限制。
- [ ] 没有提交密钥、Cookie、数据库或大文件。
