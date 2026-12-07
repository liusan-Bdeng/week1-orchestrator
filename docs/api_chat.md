> **版本提示：** 本文件保留早期 E 对接说明。1.3 实际操作、A 路径与本机配置以 [LOCAL_DEBUG.md](LOCAL_DEBUG.md) 为准。

# 第二周售后接口、节点耗时与评测跑批

在 Windows PowerShell 按 [README](../README.md) 启动第二周的本机环境。以下命令均从该环境的项目根目录执行。

## 现在就能复测

以下命令在 Python 3.11.9 容器中启动临时 HTTP 服务，运行 E 的 10 组回归。它会保存 20 条接口技术样本和 C v1.1 随包的 12 条诊断任务的结果。后者实际调用 C 的五节点编排，使用诊断图片、模拟视觉标签和种子 CSV，并检查轨迹能否离线重放。

```powershell
$testDir = (Resolve-Path -LiteralPath '.\tests').Path
docker compose --env-file .env run --rm --no-deps -v "${testDir}:/app/tests:ro" -e WEEK2_SAMPLE_OUT=/app/data/batch/week2-selftest -e WEEK2_C_SMOKE_OUT=/app/data/batch/week2-c-v11-smoke api python -m unittest discover -s /app/tests -p test_week2.py -v
if ($LASTEXITCODE -ne 0) { throw '自测失败，请查看上方失败项。' }
Import-Csv -LiteralPath '.\data\batch\week2-selftest\summary.csv' | Select-Object -First 3 task_id,status,decision,hops,gold_hit,trace_rows
Import-Csv -LiteralPath '.\data\batch\week2-c-v11-smoke\summary.csv' | Format-Table task_id,decision,hops,gold_hit,hops_hit,path_hit,trace_rows
```

技术样本包含一条刻意设置的答案不一致，用来检验 `gold_hit=0`。这些文件放在 `data/batch/week2-selftest`。正式评测使用另一输出目录。

主服务已启动后，可运行下面的命令复测 A 查询和 B 识别模块的接入。A 使用本机 Neo4j，B 的接口回归用本地模拟模型响应。

```powershell
docker compose --env-file .env exec -T -e RUN_LIVE_NEO4J=1 api python -m pytest -q -p no:cacheprovider orchestrator/tests
```

## 在 Swagger 调用 POST /chat

1. 打开 README 第 2 步打印的 Swagger 地址，展开 **POST /chat**，点 **Try it out**，选 `multipart/form-data`。
2. 图片选 `vision/testset/v_001.jpg`，`query` 填「订单号 O20261125001，手机屏幕有裂痕，能退换吗？」。
3. 点 **Execute**，在 **Server response** 查看本机实际返回。在离线演示模式下应得到 `R1`、4 跳、5 条节点轨迹和裁决「需人工」。

要换成本机照片，在 PowerShell 执行下一行，输入图片的完整路径，再把剪贴板内容粘到 `image_base64`。JPEG、PNG、WebP 均可，解码后上限为 10 MiB。评测图片请把原文件名填入 `image_name`，以便 B 按文件名查标签缓存。

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes((Read-Host '输入图片完整路径').Trim('"'))) | Set-Clipboard
```

| HTTP | 收到什么 | 如何理解 |
| --- | --- | --- |
| 200 | `task_id`、`decision`、`reason`、`rule_ids`、`hops`、`reasoning`、`rule_evidence`、`model`、`error`、`trace`、`run_id`、`duration_ms` | `reasoning` 含理由、节点路径、关系路径和规则依据。`run_id` 可定位一次执行，`duration_ms` 是 C 记录的总毫秒数。业务降级保留 C 返回的 E01～E04 与「需人工」。 |
| 400 / 413 / 415 / 422 | `code`、`message`、`task_id` | 检查图片、大小、媒体类型或请求字段。无效图片附 `error=E01`，执行前错误的节点轨迹为空。 |
| 503 | `code=workflow_unavailable` | 查看返回的 `message`，按下节补齐缺失的缓存、查询模板或订单快照基准日。 |
| 503 | `code=formal_mode_unavailable` | 正式跑批请求要求 `CHAT_TOOL_MODE=real-cache` 并开启节点轨迹。 |
| 502 | `workflow_failed` 或 `invalid_workflow_result` | 编排抛错或返回结构不符合约定；可用同一 `task_id` 检索已发生的节点调用。 |

必填字段为 `query` 和 `image_base64`。支持带有 `data:image/...;base64,` 前缀的图片。可选字段为 `task_id`、`image_name`、`order_id`、`product_id`。省略任务 ID 时由 API 生成。第一周调用方仍可用 `multipart/form-data` 提交 `query`、`order_no` 和 `image`。两种入口共用处理逻辑。

## 准备正式运行所需的材料

A 的第二周图谱已按原始 `eval/tasks.json` 核验，路径与跳数 20/20。B 第一周样图 `v_001.jpg` 用于离线诊断。正式 HTTP 评测还需要以下数据。

1. 将 20 张原图放入 `eval/images/`，文件名从 `t_001.png` 至 `t_020.png`，与标注一致。
2. 将 B 的真实识别缓存放入 `vision/cache/labels.json`。使用 B W2 的 meta/items 封装；items 键为带扩展名的真实评测图片名，条目含 status/source/image_result/image_sha256。C 只接受 ark-real 且 SHA256 匹配的条目。缓存模式在本机运行，无需模型服务密钥。
3. 将与正式标注对应的订单快照放入 `eval/orders_week2.csv`。需覆盖 20 个订单号，并提供 `order_id,product_id,signed_date,pay_time,status`。付款时间带时区，签收时间对应正式快照基准日。A 随包 10 笔订单用于演示。
4. 依照 [README 第 3 步](../README.md#3-核对标注路径与跑正式评测) 更新 `.env` 并启动。后续只替换已加载的缓存或 CSV 时，运行 `docker compose --env-file .env restart api`。

C 的五个节点依次为 `image_understand → intent_route → graph_retrieve → order_query → decide`。开启埋点时，HTTP 返回节点输入输出摘要、哈希、工具调用、毫秒耗时及错误信息。可按 `run_id` 找出同一任务的某次调用。E 对外的时间戳使用东八区。关闭 `CHAT_TRACE_ENABLED` 会关闭 E 对外输出及归档的轨迹，正式评测需开启。

## 运行正式评测

先校验数据集和配图，再运行带 `--formal` 的批处理。仅核对文字标注时，可在第一条命令末尾加 `--skip-images`。程序按 `task_id` 对齐结果，标准答案、路径、跳数和条件仅用于本地比对。

```powershell
docker compose --env-file .env exec -T api python -m eval.validate --file /app/eval/tasks.json
if ($LASTEXITCODE -ne 0) { throw '数据校验未通过，请按提示补齐后再运行正式评测。' }
docker compose --env-file .env exec -T api python /app/deploy/batch_run.py /app/eval/tasks.json --expected-count 20 --formal --out /app/data/batch/week2-formal
Import-Csv -LiteralPath '.\data\batch\week2-formal\summary.csv' | Format-Table task_id,status,decision,hops,gold_hit,hops_hit,path_hit,trace_rows,code
```

| 本地输出 | 内容 |
| --- | --- |
| `summary.csv` | 每任务一行。`gold_hit` 对照裁决，`hops_hit` 对照跳数，`path_hit` 对照路径。1 表示相符，0 表示不符，无法评分留空。还可查看运行 ID、模型、耗时、轨迹条数和错误码。 |
| `traces.jsonl` | 每行一个实际节点，按任务和执行顺序导出最近一次结果。失败留下的节点同样保留。 |
| `run.sqlite3` | 每次尝试的检查点。包括重试前的失败、HTTP 状态、推理链和轨迹，供恢复和回查。 |

中断后执行同一条命令即可续跑。相同输入、图片和地址的已完成项会跳过。临时网络故障、HTTP 408、429、5xx 默认额外重试两次。缺图、缺任务、成功返回却缺少完整轨迹会在汇总标出。标准 `t_001…t_020` 可按编号定位缺条；自定义命名无法推断缺失 ID 时，对应行留空并标 `missing_task`。退出码 0 表示各条都取得可评分的结果，1 表示有缺项或失败，2 表示数据集、参数或输出目录无法使用。更换编排版本或修复队友模块后，用新的输出目录或加 `--force` 重新评测。
