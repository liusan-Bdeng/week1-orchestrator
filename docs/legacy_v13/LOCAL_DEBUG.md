# 第二周 C 联调整合工程 1.3｜Windows / PyCharm 本地调试手册

适用：刘昕沅（C），Python 3.11，PowerShell。团队接口仍为 v1.1（签字待完成）。
这份手册是 1.3 的操作入口；旧版说明仅供历史查阅。不要把命令中的 `PS>`、`>>>` 或 Markdown 围栏复制进去。每条命令单独执行；失败先停止后续操作，保留完整报错。

## 0. 下载、解压、打开项目

1. 下载 1.3 ZIP，解压至 `D:\Agent\小组项目`。ZIP 内已有顶层 `week2_orchestrator_integrated_v13`；不要再套一层同名目录，不要覆盖 W1 或旧 W2 工程。
2. PyCharm → File → Open → 选中 `week2_orchestrator_integrated_v13`，点击底部 Terminal（PowerShell）。
3. 在终端执行：

```powershell
cd "D:\Agent\小组项目\week2_orchestrator_integrated_v13"
Get-Location
Test-Path .\orchestrator\local_check.py
Test-Path .\graph\week2\retrieval.py
py -3.11 --version
```

两个 Test-Path 必须都是 True；最后应是 Python 3.11.x。没有 `py` 时，先安装 Python 3.11 并启用 launcher；如果你的 Python 3.11 已在 PATH，可以手动执行 `python -m venv .venv`（先确认 `python --version`）。

## 1. 第一次调试：一键完成（不需要数据库、Docker、密钥）

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\local_debug.ps1 -Install
```

此脚本只在本项目创建 `.venv`、安装 C/E 统一锁定依赖、检查依赖、执行本地检查。Bypass 仅用于这次启动的子进程，不要求全局修改执行策略。不连接 Neo4j、不调用付费 API、不删除数据库。默认必须使用真实 LangGraph，不会悄悄切换离线引擎。

如果脚本运行失败，请从以下手动步骤定位。已经安装依赖后，再次执行可去掉 `-Install`。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt -i https://pypi.org/simple
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_check --out logs/v13_local
```

PyCharm 右下角 Interpreter / Settings → Python Interpreter → Existing interpreter 选择新工程 `.venv\Scripts\python.exe`。不要沿用旧工程的 venv。A/B/E 各自原始依赖说明保留，但集成环境以根 requirements.txt 为准；不要再分别安装冲突的锁版本。E 镜像的完整依赖锁由 E 配合验证。

检查输出：

- `State fields: 16 16 PASS`：文档与代码，3个 Required 字段。
- pytest：看最后一行通过/跳过/失败数。打包环境实测 165 passed, 6 skipped（缺 LangGraph、Neo4j 驱动及实时库；Python 3.13 沙箱，非目标 3.11）。本机依赖齐备后跳过应减少，正式结果以本机为准。
- A seed 校验、D 任务结构校验、B 注入异常降级通过；A 路径专项 20/20（Gold 给出的查询条件，只测 A 路径，不是端到端）。
- strict 与 demo 两组独立诊断各20次、各100行；每组20/20双重放。终端应显示 engine=LangGraph。strict 无阈值/成因证据时可返回需人工，不是程序失败。
- `LOCAL DIAGNOSTIC PASS; formal_ready= False`：本地诊断通过，正式输入仍缺项（现有材料预期如此）；不是整周通过。

在 PyCharm 项目树打开 `logs/v13_local/local_status.json` 和 `formal_preflight.json`。若有 FAIL，先看同名 `.txt` 日志。可以执行 `Get-Content logs/v13_local/local_status.json -Encoding UTF8`。保留本机截图，不要把旧沙箱结果当作你的 Windows 结果。

## 2. 手工运行五节点（已完成第1节即可）

默认严格策略，B 提交的 mock 识别 + A 原始 retrieve 的 CSV 模拟：

```powershell
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode seed-vision-mock --as-of 2026-11-28 --image vision/testset/v_001.jpg --query "订单号 O20261125001，申请退换" --trace logs/v13_single.jsonl --mermaid logs/v13_workflow.mmd
```

预期 engine=LangGraph，五节点按 `image_understand → intent_route → graph_retrieve → order_query → decide`，R1、4跳、证据四键、订单五键、error=null。严格裁决为需人工（B 标签不足以证明实际阈值和成因）。A 的真实 Python 检索函数被调用，但 CSV 模拟并不是 Neo4j 执行 Cypher。

如需展示三类裁决，分别复制以下四条（前3条显式演示假设；第4条验证 A 的窗口优先建议）。同一参考日只是 A 演示订单的固定日期，不是 D 正式评测日期。

```powershell
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125001，申请退换"
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/stain.png --query "订单号 O20261125003，申请退换"
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125002，申请退换"
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-window-first --image orchestrator/fixtures/images/crack.png --query "订单号 O20261128005，申请退换"
```

预期依次 R1 4跳 可退换、R3 4跳 不可退换、R2 3跳 需人工、R1 3跳 不可退换（9天 > 7天，读取 A 新属性 outside_window_decision，reason 标注待会签）。去掉最后一条的 `--a-window-first` 时，遵守 D v1.1 §8.1，空证据转人工。不能用演示结论计算 Gold 正式准确率。

异常案例：

```powershell
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --image orchestrator/fixtures/images/not_exists.png --query "订单号 O20261125001，申请退换"
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --image orchestrator/fixtures/images/crack.png --query "商品编号 P007，申请退换"
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --image orchestrator/fixtures/images/crack.png --query "商品编号 P001，订单号 UNKNOWN，申请退换"
```

应分别 E01、E02、E03，decision=需人工。B 的超时/429/非法响应注入测试见 `logs/v13_local/b_fallback.txt`，不需要发网络请求。

## 3. Trace 与重放（C2-4）

一键已做 strict/demo 两轮。也可以手工再跑一次独立记录：

```powershell
.\.venv\Scripts\python.exe -m orchestrator.week2_debug --out logs/v13_manual
(Get-Content logs/v13_manual/trace_sample.jsonl).Count
.\.venv\Scripts\python.exe -m orchestrator.replay --trace logs/v13_manual/trace_sample.jsonl --out logs/v13_manual/replay_checked.json
.\.venv\Scripts\python.exe -m orchestrator.check_trace --trace logs/v13_manual/trace_sample.jsonl --summary logs/v13_manual/run_summary.json --structure-only
```

预期100行、20次每次seq=1..5、两次重放摘要一致。W2 C2-4 核心是 ≥15行、结构及双重放一致；`--structure-only` 仍报告实际耗时而不把 W1 <20% 指标作为 W2 的退出条件。如果要复核 W1 耗时要求，去掉 `--structure-only` 执行原命令，FAIL 就如实记录。新版内存缓冲后统一落盘、真实 invoke 计时，不能保证不同 Windows 环境误差 <20%；不允许加 sleep、伪造时长或强制改 PASS。新轨迹版本 `week2-c-v1.1-r3`，不与旧日志混用。重复执行 week2_debug 会重写该输出目录的轨迹；需要保留历次证据请改用新的 --out。

## 4. 真实 B 视觉先联调（没有 Neo4j 时可做，可选）

必须获得 B 授权的真实 Ark 配置（可能产生费用）。在 PyCharm 创建 `vision/.env`（仅不存在才复制模板）：

```powershell
if (-not (Test-Path vision/.env)) { Copy-Item vision/.env.example vision/.env }
```

编辑 `vision/.env` 的 `ARK_API_KEY`、`ARK_VISION_MODEL`、`VISION_PROVIDER=ark`，使用 B 实际授权值，不要把密钥发到群里或提交。模型 ID 不是 v1.1 的 model 输出字符串。然后：

```powershell
.\.venv\Scripts\python.exe -m orchestrator.demo_e2e --mode seed-vision-live --as-of 2026-11-28 --image vision/testset/v_001.jpg --query "订单号 O20261125001，申请退换" --trace logs/v13_b_live.jsonl
```

检查 model 不含 mock、error=null、五节点日志；严格需人工也可能正确。仅证明 B/C 真实接口加 A CSV，不是正式撤 Mock。E04 应检查 B 密钥、额度、模型 ID、网络；不可自动切回 mock 后称为真实结果。

## 5. 本机 Docker 启动真实 A Neo4j + E API

此阶段需要 Docker Desktop（Linux containers）可用，安装或启动 Docker Desktop 后先 `docker version`（同时有 Client/Server）、`docker compose version`。确认 8000、7474、7687 端口没有其他服务；若旧工程占用，先在旧项目按其说明停止服务，勿删除旧卷。新工程默认独立项目名及独立数据库卷。不要执行 `down -v`、`--reset`、全局删除容器等操作。首次构建需要网络及下载权限，镜像与锁来自 E，未在沙箱实建。

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\setup-local.ps1
$dc = @('--env-file','.env','-f','deploy/docker-compose.yml','-f','deploy/docker-compose.week2.yml','--profile','week2')
docker compose @dc build api
docker compose @dc up -d
docker compose @dc ps -a
```

每条结束后检查返回结果。初次 `init-data` 可能尚在等待 Neo4j 健康；再执行 `ps -a` 查看。期望 neo4j、api healthy，init-data Exited (0)。如果失败：

```powershell
docker compose @dc logs --tail 80 neo4j
docker compose @dc logs --tail 80 init-data
docker compose @dc logs --tail 80 api
```

不要贴包含密码的 `.env` 或完整环境输出。注意此处挂载 `graph/week2/seed`，E 调用 A 原始 `graph/week2/init_graph.py`；根 `graph/init_graph.py` 是 W1 历史程序，不应在 W2 库运行。若已有 `.env`，setup 不覆盖，应确认 GRAPH_SEED_VERSION=week2、CHAT_TOOL_MODE=demo、ORDER_AS_OF=2026-11-28；不要将旧 W1 环境复制进来。

初次 smoke 使用真实 Neo4j 和 B mock（不调用收费视觉）。按顺序执行：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/version
docker compose @dc exec -T api python graph/week2/verify_week2.py --env-file /app/.env --json /app/data/v13_graph_verify.json
docker compose @dc exec -T api python graph/week2/retrieval.py --self-test --env-file /app/.env
docker compose @dc exec -T api python eval/path_check.py --tasks eval/tasks.json --env-file /app/.env --out-dir /app/data/v13_a_path
docker compose @dc exec -T -e RUN_LIVE_NEO4J=1 api python -m pytest -q -p no:cacheprovider orchestrator/tests
.\.venv\Scripts\python.exe -X utf8 -m deploy.smoke_check --out data/batch/v13_http_smoke
```

健康预期 ok/connected，四字段。A 的报告预期 38 节点/33 关系、7个Standard、10笔Order，具体以 A verify 输出为准；路径专项20/20是 Gold 条件驱动的 A 路径复核。HTTP smoke 预期 `chat=需人工, model=mock-deterministic-1.0, rules=[R1], hops=4, trace_rows=5`；演示接口拒绝正式请求503是正确行为。若环境依赖导致构建失败，保存 E 的实际 pip 或 Docker 输出，找 E 核对锁定版本与镜像，不要盲目大幅更改版本。

## 6. C2-5 同一任务撤 Mock 前后对照

第5节完成后，获取 B 授权，在项目**根目录** `.env` 添加实际 `ARK_API_KEY`、`ARK_VISION_MODEL` 和 `VISION_PROVIDER=ark`（Docker 从根 `.env` 注入；不是前面本机 vision/.env）。可保持 CHAT_TOOL_MODE=demo 进行对照脚本；脚本自行选择 after 真实视觉。配置后重建 api（若代码已经 bind mount，无需再次 build）：

```powershell
docker compose @dc up -d --force-recreate api
docker compose @dc exec -T api python -m orchestrator.compare_modes --task-id c_w2_compare --image vision/testset/v_001.jpg --query "订单号 O20261125001，申请退换" --as-of 2026-11-28 --out /app/data/batch/v13_compare
```

同样 query/image/date/order，before=A CSV+B mock，after=A 真 Cypher+B Ark，均用 LangGraph 严格裁决。看 `data/batch/v13_compare/comparison.json`、`before.jsonl`、`after.jsonl`，真实图谱来源 neo4j-a3、adapter graph.week2.retrieval.retrieve、query_failed=false、真实模型非 mock、订单存在、5节点、error=null、重放通过。`RUN_PASS_PENDING_E_F_CONFIRMATION` 才可提交待 E/F 确认的运行证据；RUN_FAIL/BLOCKED 先排错。不要使用 `--offline-before-only` 冒充真实对照。

## 7. D 正式20条：先补齐材料，再运行

本次实际材料预检：20任务，A 10笔订单仅匹配1笔；匹配的 t_006 在 A 的演示日 11/28 算签收1天，而文本要求第7天；0/20正式图；0/20真实缓存，B 提供的20缓存均 mock-demo。`eval/tasks.json` 为 D 原文未改；A 的任务副本内容相同。不能从 gold_path 生成订单、不能用 B 的 v_001～v_020 冒充 t_001～t_020、不能用 query 声称的天数覆盖订单事实。D/F 需统一日期及裁决冲突（详见 integration_log.md）。

先复现预检：

```powershell
.\.venv\Scripts\python.exe -m orchestrator.preflight --cache vision/cache/labels.demo.json --as-of 2026-11-28 --out logs/v13_preflight_received.json
```

退出码2、ready=false 预期；不是代码故障。请 A/D 提供正式订单 CSV（格式与 A orders.csv 一致，包含 pay_time、signed_date），存 `eval/orders_week2.csv`；D 提供原始 PNG 至 `eval/images/t_001.png`～`t_020.png`；B 提供以同一图像生成的真实缓存至 `vision/cache/labels.json`，含原图SHA256和真实来源。得到 B 授权才可自行建真实缓存（产生费用）：

```powershell
.\.venv\Scripts\python.exe -X utf8 vision/build_cache.py --images-dir eval/images --cache vision/cache/labels.json --provider ark
```

先填由 D/F 确认的评测参考日（不要直接输入示例日期）：

```powershell
$asOf = Read-Host '请输入D/F确认的日期 YYYY-MM-DD'
.\.venv\Scripts\python.exe -m orchestrator.preflight --orders eval/orders_week2.csv --cache vision/cache/labels.json --as-of $asOf --out logs/v13_formal_preflight.json
```

必须 ready=true 且 D/F 会签裁决口径，再进行正式跑批（本版本默认严格 v1.1，不能用演示策略）。在根 `.env` 里将 C_ORDERS_CSV=/app/eval/orders_week2.csv、C_VISION_CACHE=/app/vision/cache/labels.json、ORDER_AS_OF=已确认的真实日期、CHAT_TOOL_MODE=real-cache、CHAT_TRACE_ENABLED=1。检查 `GRAPH_SEED_VERSION=week2`。如确实会签改变规则，先更新团队契约与 C 的正式实现再评测。运行：

```powershell
docker compose @dc up -d --force-recreate api
docker compose @dc exec -T api python -m eval.validate --file eval/tasks.json
docker compose @dc exec -T api python deploy/batch_run.py /app/eval/tasks.json --expected-count 20 --formal --out /app/data/batch/week2-formal-v13
Import-Csv .\data\batch\week2-formal-v13\summary.csv | Format-Table task_id,status,decision,hops,gold_hit,hops_hit,path_hit,trace_rows,code
```

先确认 validate 通过。正式评分要求真实 A native Neo4j 路径、真实视觉缓存哈希、真实订单、无演示假设；上游失败不计为正确。修订输入后用新的输出目录，避免续跑复用旧结果。D/F 负责最终评测与报告，C 保留轨迹与工具失败归因，不改 gold。

## 8. 排错速查

| 现象 | 应对 |
|---|---|
| No module named orchestrator | cd 项目根；用 `-m orchestrator.xxx` |
| 找不到 .venv | 执行第1节创建/安装；显式调用新 venv Python |
| pip 找不到锁定版本/代理失败 | 保留完整 pip 错误；先核对 Python 3.11 和网络；勿改全部版本；请 E 核对锁 |
| 中文乱码 | `$env:PYTHONUTF8='1'`；Python 命令 `-X utf8` |
| State 16/16 FAIL | 查看 state_check.json，勿改 D 原文或重复插表 |
| E01 | 确认图片路径、文件是否有效 |
| E02 | 检查 product_id、A 是否有规则、实际 query_failed 及 Neo4j 配置 |
| E03 | 检查订单 ID、参考日和完整五字段；勿用 Gold 补造 |
| E04 | 检查 B 响应、额度和模型配置；B 负责超时重试 |
| Trace 结构通过但耗时失败 | 原始时间保留；W2 按双重放/结构核验，W1 计时另记 |
| formal_ready=false | 看 formal_preflight.json；补齐材料，不是把 false 改 true |
| 端口冲突 | 先确认旧服务；经确认停止旧服务或请 E 改本项目端口 |
| /health degraded | Neo4j 未连；日志、容器健康、初始化；HTTP仍应200 |

完成后可安全停本项目（保留数据）：`docker compose @dc stop`。

## 9. 个人验收和 Git

按 `docs/week2_acceptance/验收自查.md` 逐项记录。保存本机 pytest、State、A seed、100行/重放、实际容器校验、真实对照和群内会签证据；日报、三次有意义 Git 提交、个人签字由本人完成。先 `git status` 和 `git diff --check`，不得提交 `.env`、`.venv`、真实密钥、未经许可的原图/真实视觉缓存/敏感日志。组内验收通过后才按小组命名制度冻结 current/W2。同样，不要提交本手册里带真实环境信息的私有日志到公开仓库。原 1.3 打包测试为沙箱离线实测，正式 LangGraph/Neo4j/Docker/Ark 在当前环境未运行。

安全补充：工程不附实际.env；A三份说明中原有凭据已脱敏。请勿复用旧共享演示口令；由 setup-local.ps1 生成本项目专用密码。
