# 安全策略

## 支持版本

| 版本 | 支持 |
| --- | --- |
| 0.1.x | 是 |
| 更早版本 | 否 |

## 报告漏洞

请使用 GitHub Security Advisories 私下报告：

`https://github.com/AiLunSin/event-timeline-engine/security/advisories/new`

不要在公开 Issue 中提交：

- API key、Token、Cookie 或登录态。
- 可被利用的漏洞细节。
- 用户隐私数据或抓取到的个人信息。
- 完整的 `.env` 文件。

请提供：

- 受影响版本或 commit。
- 复现步骤与最小输入。
- 影响范围。
- 建议的修复方式（如有）。

## 响应

维护者会在合理时间内确认收到并评估影响。修复完成前，请避免公开细节。MVP 阶段为个人维护项目，响应时间不构成服务承诺。

## 安全边界

- API 默认无鉴权，只应绑定 `127.0.0.1` 或放在自有访问控制之后。
- 不要将 `.env`、数据库或日志提交到仓库。
- 采集器不发送 Cookie，不绕过登录、验证码或 robots.txt。
- 启用 LLM 摘要时，密钥只从环境变量读取。
