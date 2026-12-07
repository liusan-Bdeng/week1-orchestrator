# v1.4 本机验收执行手册（Windows / PowerShell）

**适用对象：** 负责 C 编排及工具层的同学，现场使用自己的电脑终端演示。工程版本 v1.4，接口版本 v1.1。

## 0. 验收边界（演示前先说明）

没有 D 模块 `eval/tasks.json` 对应的 20 张正式图片，因此分三层展示：

1. 基础验收：不需要新图片、Docker、Neo4j、模型密钥。执行真实意图/订单节点，读取 A 提交的 CSV 数据并通过 A 原始检索流程做本地查询诊断，检查裁决选择器、缺图降级、LangGraph 五节点轨迹及双重放。
2. 可选真实联调：启动独立 Neo4j 并导入 A 种子；可不使用图片，直接分项测试图谱及裁决节点；如有 Ark 密钥，则用工程已有 B 样例图调用真实视觉模型，执行完整流程。
3. 正式评测：D 的 20 张对应图片、订单数据、真实 B 缓存、规则口径全部就绪才能验证原始 Gold 一致性。不得重命名 B 样例图冒充 D 图片，不得修改 Gold 或用 query/Gold 标签填充视觉结果。

本手册按 Windows 10/11 + PowerShell + Python 3.11 编写。macOS/Linux 的虚拟环境命令另附。基础验收首次安装依赖需要联网；之后无需网络。当前交付环境无法安装 LangGraph/Neo4j，本手册的基础用例已实际用 `--offline-diagnostic` 验证；真实 LangGraph、Windows 和真实 Neo4j/Ark 命令需在你的本机复测。

## 1. 解压并打开终端

将 ZIP 解压，例如 `D:\projects\week2_v14`。进入包含 `README.md`、`requirements.txt`、`orchestrator`、`graph` 的目录。在资源管理器地址栏输入 `powershell` 回车，或者在 VS Code 用“文件→打开文件夹”，选择工程目录，然后“终端→新建终端”。

```powershell
Get-Location
Get-ChildItem
py -3.11 --version
```

应看到 Python 3.11.x；如 `py` 不存在，先安装 Python 3.11（python.org），勾选 PATH，重开终端。若你打开了 ZIP 解压后的外层目录，先 `cd .\week2_v14`。下列命令均从实际工程根目录执行。

## 2. 创建虚拟环境并安装依赖（仅首次）

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "import langgraph.graph, neo4j, PIL; print('DEPENDENCIES OK')"
$env:PYTHONUTF8 = '1'
```

使用 `.venv\Scripts\python.exe` 是为了避免 PowerShell 执行策略或全局 Python 环境问题，无需激活虚拟环境。安装报错时可重试 `-i https://pypi.org/simple`，保留原报错，不要把缺依赖当作通过。

也可以用项目自带脚本替代上面的安装和全量运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\local_debug.ps1 -Install
```

已安装时不需要 `-Install`。如果 PowerShell 终端乱码，先设置 `PYTHONUTF8`，并优先查看生成的 UTF-8 JSON 文件。

## 3. 一键验收（建议现场第一条命令）

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance
$LASTEXITCODE
```

预期关键输出（依赖正确时使用真实 LangGraph）：

```text
[PASS] intent: 14 cases
[PASS] order: 5 cases
[PASS] decide: 3 cases
[PASS] trace: 3 cases
[FORMAL] BLOCKED_INPUTS images=0/20 orders=1/20 cache=0/20
LOCAL CHECKS COMPLETE (not formal Gold certification): logs/v14_local
```

`0` 表示本机分项检查成功；`BLOCKED_INPUTS` 是正式评测阻塞，不是全部验收通过。输出文件位于 `logs/v14_local/`，含 `all_report.json`、`trace.jsonl`、`run_summary.json`、`replay_results.json`。每次运行 trace 步骤会重建本地轨迹文件，建议演示前备份旧证据或另设 `--out logs/my_demo`。

如果无法安装 LangGraph，但已安装其他所需包：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --offline-diagnostic --out logs/offline_demo
```

该命令明确改用原节点的顺序调用，只能标为离线诊断，不能冒充真实 LangGraph 运行。默认命令不会自动降级。

## 4. 按四项要求逐条演示

### 4.1 intent_route 三值、字段隔离、脏输入

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --step intent
```

展示正常 5 条 query：退货、换货→售后退换；保修、维修→售后咨询；天气→其他。另检查符号、数字字符串、控制字符、None、整数、列表、字典、空字符串及空白。

结果：14 条均不抛异常，节点只写 intent/product_id/error。非字符串与无意义文本归其他；空字符串和纯空白按照 v1.1 §4.2 保留 E02。若验收老师将“不报错”定义为连 E02 都不允许，需先让团队确认修改契约；当前未擅改 v1.1 文档。

### 4.2 order_query 真实订单文件 + 查无订单 E03

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --step order
```

正常订单 O20261125001、商品 P001，固定参考日 2026-11-28，签收 6 天。实际读取 `graph/week2/seed/orders.csv`，正常结果包含且只包含 `order_id`, `product_id`, `pay_time`, `signed_days`, `status` 五个字段。不存在的订单返回：

```json
{"order_info": null, "error": "E03"}
```

五个专项覆盖正常、查无订单、商品不匹配、多个订单号和缺商品 ID。注意最后一种为 E02，符合契约。

### 4.3 decide 三档规则选择与严格裁决

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --step decide
```

展示 3 个 A 文件中真实存在的商品、订单、规则。为了不用图，分项测试明确给节点传入手工标签（不是视觉工具返回，不读取 Gold 标签，也不运行 image_understand）。本地 CSV 查询经 A 原始 retrieve 流程处理，不能等同真实 Neo4j。三个 `selector_verified_conditions` 输出来自规则字段（测试显式假设条件已经核验）：

| 商品 | 规则 | 选择器结论 |
|---|---|---|
| P001 手机 | R1 | 可退换 |
| P003 家电 | R2 | 需人工 |
| P005 服饰 | R3 | 不可退换 |

随后输出实际 `actual_strict_decide`，现有规则阈值是自然语言，视觉契约不能证实成因和文字阈值，且 P005 当前订单超窗，因此严格实际结果均为需人工。三档选择器测试通过不是三条完整裁决均正确，不能当作 Gold 答案准确率。原 demo 强行把可退换改不可退换的固定分支已删除，生产模式拒绝未会签演示策略。

### 4.4 seq 1..5 连续与两次重放

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --step trace
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.check_trace --trace logs/v14_local/trace.jsonl --summary logs/v14_local/run_summary.json --structure-only
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.replay --trace logs/v14_local/trace.jsonl --out logs/v14_local/replay_checked.json
```

预期 3 次原始运行、每次 5 行轨迹、共 15 行，seq=[1,2,3,4,5]；每次重放两次，业务摘要 SHA256 一致。三个用例为不存在的图片、不可读文件、未提供图片，真实文件检查触发 E01 → 需人工。后续节点可能标记 skipped；这不是五个节点业务成功调用。`--structure-only` 不声称耗时误差达标；原始时间如实记录。

```powershell
Get-Content logs/v14_local/replay_checked.json -Encoding UTF8
Get-Content logs/v14_local/trace.jsonl -Encoding UTF8 | Select-Object -First 5
```

重放只使用原运行记录的工具 I/O 来复算节点，不创建模拟业务证据，正常运行不调用重放适配器。

### 4.5 Mock 与源码审查

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest orchestrator/tests -q -rs
Get-ChildItem orchestrator,vision,api -Recurse -Filter *.py | Select-String -Pattern 'def mock_recognize|class MockGraphTool|def mock_tools|def _mock_recognize'
Get-ChildItem orchestrator -Recurse -Filter *.py | Select-String -Pattern 'class JsonOrderTool'
```

第一个源码搜索应无输出；第二个应定位到 `orchestrator/nodes/order_query.py`，原 `tools/order_tool.py` 仅兼容导入。旧版依赖 Mock 的测试和脚本已收录到 `docs/legacy_v13` 文本档案中（不执行），现行测试为 10 个专项测试函数，含一个真实 LangGraph 检查；缺 LangGraph 时该测试 skip。Mock 字样仍可能出现在拒绝非法 provider/cache 的校验代码中，不代表存在模拟返回。CSV 查询诊断是显式模式，使用 A 真实数据和本地 query session，并非真实数据库。若老师要求所有图谱调用必须实际 Neo4j，则继续第 5 节。

## 5. 可选：本机真实 Neo4j，无需图片

前提：Docker Desktop 已启动，或有专门用于本工程的本地 Neo4j 5.x。不要对已有生产库运行重置命令。下面使用项目 Compose 仅启动 Neo4j 服务。

```powershell
Copy-Item .env.example .env
notepad .env
```

将 `NEO4J_PASSWORD=` 改为你自己选择的至少 8 位密码；保留 `NEO4J_URI=bolt://localhost:7687`、`NEO4J_USER=neo4j`、`NEO4J_DATABASE=neo4j`、`ORDER_AS_OF=2026-11-28`。不要将真实密码或模型 Key 提交到仓库。已有 `.env` 时不要覆盖，直接编辑。

```powershell
docker compose --env-file .env -f deploy/docker-compose.yml up -d neo4j
docker compose --env-file .env -f deploy/docker-compose.yml ps
```

健康状态为 healthy 后：

```powershell
.\.venv\Scripts\python.exe -X utf8 deploy/init_data.py --snapshot week2
.\.venv\Scripts\python.exe -X utf8 graph/week2/retrieval.py --product-id P001 --damage-types 裂痕 --signed-days 6
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.local_acceptance --step decide --graph neo4j --out logs/neo4j_demo
```

预期 Neo4j 种子项目节点 38、关系 33。最后一条调用真实 A Neo4j 适配器及订单文件，仍使用明确的手工标签输入做分项验证，无需图片或模型 Key。若已有旧数据，使用独立 Compose 项目或新库，切勿直接删数据。

## 6. 可选：用工程已有 B 图片做一条真实全链路

工程自带 `vision/samples/sample_crack.jpg`、`sample_stain.jpg`、`sample_package.jpg` 和 `vision/testset/v_001.jpg` 等 20 张 B 独立测试图片，无需你再收集 20 张。它们不属于 D 的正式任务。

只有你有权限使用的 Ark API Key 和实际视觉模型 ID 时才运行本节；可能产生模型调用费用。先编辑根目录 `.env`，配置 `ARK_API_KEY`、`ARK_VISION_MODEL`、`VISION_PROVIDER=ark`。如果有正确密钥但结果 E04，检查账户权限、模型 ID、网络和限额。

```powershell
.\.venv\Scripts\python.exe -X utf8 vision/damage_detector.py --image vision/samples/sample_crack.jpg --provider ark
```

应查看 `error`、`model`、`damage_types`。成功必须为真实模型返回，不能指定 mock。没有 Key 时会返回 E04，不会自动生成裂痕标签。

若第 5 节 Neo4j 已启动并导入：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.demo_e2e --mode real --snapshot week2 --as-of 2026-11-28 --task-id local_live_001 --image vision/samples/sample_crack.jpg --query "订单号 O20261125001，申请退换" --trace logs/live_demo/trace.jsonl
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.replay --trace logs/live_demo/trace.jsonl
```

这是真实 B→C→A→订单→decide 的调用路径，但最终结论取决于实际识别及规则证据，不保证可退换。没有 Neo4j 可将 mode 换 `a-seed`，则 A 只是 CSV 查询诊断，B 仍真实调用。

演示结束后，如仅本次启动过 Docker 服务，可停止服务（不删除数据卷）：

```powershell
docker compose --env-file .env -f deploy/docker-compose.yml stop neo4j
```

## 7. 正式 Gold 验收（当前阻塞）

```powershell
.\.venv\Scripts\python.exe -X utf8 -m eval.validate --file eval/tasks.json --skip-images
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.preflight --as-of 2026-11-28 --out logs/v14_local/formal_preflight.json
$LASTEXITCODE
```

当前预检应显示 20 条任务、0 张正式图、1 笔有效匹配订单、0 条真实缓存，并报告签收天数冲突；退出码 2 是输入阻塞。不要为迎合 Gold 人工填充缺失订单、图片或模型结果。

以后拿到 D 正式图片和订单，再经团队确认参考日及规则证据口径，用真实 Ark 生成缓存并预检：

```powershell
.\.venv\Scripts\python.exe -X utf8 vision/build_cache.py --images-dir eval/images --cache vision/cache/labels.json --provider ark
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.preflight --as-of 2026-11-28 --cache vision/cache/labels.json
.\.venv\Scripts\python.exe -X utf8 -m orchestrator.evaluate --tasks eval/tasks.json --as-of 2026-11-28 --cache vision/cache/labels.json --out logs/formal_eval
```

以上假定团队仍确认 2026-11-28 为基准且正式订单文件已按团队交付更新；否则三个相关步骤需使用统一实际日期及 `--orders` 路径。正式评测需 Neo4j 运行，只有 20 条真实可评分任务及相应正确率、轨迹重放均达标才能签字。

## 8. 常见问题

| 现象 | 处理 |
|---|---|
| No module named langgraph | 用虚拟环境的 Python 安装 requirements.txt；缺依赖的离线诊断不能叫 LangGraph 通过 |
| 找不到 eval/tasks.json | 当前目录不对，`Get-Location`、`Get-ChildItem` 检查 |
| E01 | 图缺失或不可读，缺图专项预期结果 |
| E02 | 检查空 query、商品 ID、图谱证据及依赖 |
| E03 | 订单缺失、无效或商品不一致；查无订单专项预期结果 |
| E04 | 检查真实视觉 Key、模型、网络；无 Key 不应生成标签 |
| Neo4j ServiceUnavailable | 确认数据库运行、端口、密码与 .env |
| BLOCKED_INPUTS | 正式数据不足；仍可展示本机分项结果 |

macOS/Linux 使用 `python3.11 -m venv .venv`，随后 `.venv/bin/python -m pip install -r requirements.txt`，所有 `.\.venv\Scripts\python.exe` 替换为 `.venv/bin/python`；终端设置 `export PYTHONUTF8=1`。`$LASTEXITCODE` 改用 `echo $?`。

## 9. 现场展示顺序（建议）

先展示工程目录和 `eval/tasks.json` 原样；运行一键验收；逐项展示 intent 和 order；展示三档选择器与严格裁决的区别；运行重放并展示 SHA256；搜索非订单 Mock 定义；最后展示正式预检阻塞。若现场有 Neo4j，再展示真实检索及单图真实模型调用。报告中如实区分已通过的本机分项、离线诊断和正式未验收项。


> 历史 v1.4 手册：最终整改后 a-seed/seed-vision-live 已停用；新命令以 FINAL_ACCEPTANCE.md 为准。
