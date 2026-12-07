> **版本提示：** 本文件保留早期 E 对接说明。1.3 实际操作、A 路径与本机配置以 [LOCAL_DEBUG.md](LOCAL_DEBUG.md) 为准。

# E-3 健康接口 · v0.1.0

`GET /health` 在正常与降级状态均返回 HTTP 200。`status` 是服务状态，取 `ok` 或 `degraded`。`neo4j` 是最近一次数据库探测结果，取 `connected` 或 `disconnected`。`version` 是版本字符串，`ts` 是本次 HTTP 响应的 UTC+08:00 的 ISO 8601 时间。`GET /version` 返回 `{"version":"0.1.0"}`。

在 `/docs` 展开 `GET /health` 或 `GET /version`，对应接口的「Responses」区会显示实时响应，包括实际返回的 JSON、HTTP 状态码和浏览器测得的耗时。接口展开时约每秒请求一次，折叠后停止刷新。`/health` 的 `ts` 随请求更新。[Swagger 实机截图](week1_acceptance/api_health_swagger_20261128.png)

后台通过 Neo4j driver 探测，单次限时 2 秒，完成后间隔 250 毫秒再次探测。HTTP 读取最近结果。停库后可等待约 3 秒再采样；启库后等待 Compose healthy。

```powershell
curl.exe -fsS -w '\nHTTP %{http_code}  %{time_total}s\n' http://127.0.0.1:8000/health
docker compose stop neo4j
Start-Sleep -Seconds 3
curl.exe -fsS -w '\nHTTP %{http_code}  %{time_total}s\n' http://127.0.0.1:8000/health
docker compose up -d --wait
curl.exe -fsS -w '\nHTTP %{http_code}  %{time_total}s\n' http://127.0.0.1:8000/health
curl.exe -fsS http://127.0.0.1:8000/version
```

2026-11-28 在本机 `week1-demo` 依次采集正常、停库和恢复三次响应。耗时来自 curl 的 `time_total`，均小于 500 毫秒。`/version` 的输出在停库期间取得。

```text
{"status":"ok","neo4j":"connected","version":"0.1.0","ts":"2026-11-28T14:03:02.088647+08:00"}
HTTP 200  0.002105s
{"status":"degraded","neo4j":"disconnected","version":"0.1.0","ts":"2026-11-28T14:03:05.736839+08:00"}
HTTP 200  0.002397s
{"status":"ok","neo4j":"connected","version":"0.1.0","ts":"2026-11-28T14:03:23.682332+08:00"}
HTTP 200  0.007508s
{"version":"0.1.0"}
```
