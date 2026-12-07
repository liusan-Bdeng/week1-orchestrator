# v1.4 最终整改：无非订单模拟工具，本机验收指南

## 1. 验收边界（请先阅读）

本版从用户上传的 week2_v14_o.zip 修改。保留七个 tests 文件、v1.1 State 与接口字段、原始 eval/tasks.json、A 种子 CSV/Cypher、B 图片与真实 Ark 调用代码；未新增 pip 依赖。**不虚构视觉识别结果、不用 Gold 标签替代模型、不重新命名图谱模拟类以逃避检查。**

- `vision-unavailable`：明确的异常演示模式，不连接图谱，不调用模型；缺图 E01、可读图但视觉停用 E04，`image_result=null`、`decision=需人工`，保留 seq 1..5。这是异常集成测试，不是正常全链路成功。E04 原契约主要是模型超时；这里沿用工程现有的 E04 服务异常收敛行为，停用映射仍应由 B/D/E 确认，不修改原始契约文档。
- `real` / `a-neo4j`：只允许实际 Neo4j；默认 VISION_PROVIDER=disabled，不调用未经确认的视觉模型。可读图片仍降级 E04，不能宣称视觉识别已通过。图谱独立查询不依赖 B。
- `real-cache`：只接受真实 B 缓存来源、原图片 SHA256 及契约校验；并非仅凭来源声明即可证明模型可靠。
- `--mode a-seed`、`seed-vision-live`、原 `--smoke` 模拟跑批均停用。历史日志/文档不是当前运行证据。专用 replay 只消费已录制工具调用，不参与线上裁决；测试中的显式条件是节点输入，不是伪造模型返回。
- 目前正式预检：20任务，0对应图片，0真实标签缓存，1可用对应订单，t_006 天数冲突。正式 Gold 未验收。A 的标准是自然语言（例如裂痕长度≥5mm或影响显示），v1.1 B 七字段不能充分确认物理阈值及真实成因。`a_decision.py` 现有严格路径因此保守转人工；v1.1 §8.1 还规定空 rule_evidence 一律转人工，与 A 的超窗 3 跳策略需要会签。即便日后有图片，也不能承诺正式 Gold 20/20；须补可验证证据及对齐业务口径。

## 2. 本机打开与基础验收（不需要 Neo4j、API Key 或正式图片）

解压到新目录，在新目录根部打开 PowerShell。复用原先虚拟环境解释器（不要移动旧 .venv）。执行：

```powershell
python -c "import sys; print(sys.executable)"
python -m pip check
python -c "import langgraph, neo4j, pydantic, pytest, PIL; print('依赖导入成功')"
$env:PYTHONUTF8 = '1'
$env:VISION_PROVIDER = 'disabled'
$env:RUN_NEO4J_TESTS = '0'
python -X utf8 tests/test_all.py
```

如解释器依赖缺失，只对正在使用的环境执行 `python -m pip install -r requirements.txt`。不要复制终端提示符。

单项命令：

```powershell
python -X utf8 -m pytest tests/test_intent_route.py -v -s
python -X utf8 -m pytest tests/test_order_query.py -v -s
python -X utf8 -m pytest tests/test_decide.py -k test_rule_driven_decision -v -s
python -X utf8 -m pytest tests/test_trace.py -v -s
python -X utf8 -m pytest tests/test_replay.py -v -s
python -X utf8 -m pytest tests/test_mock.py -v -s
```

trace/replay 会重建独立的 JSONL；新增可读的临时白图只用于验证文件可读、模型停用异常处理，无任何标签或推断。Mock 审查保留原有严格 AST 扫描，并加测 disabled 不产生成功结果。扫描只是定向证据，不是对所有可能代码的数学证明。

## 3. Neo4j 真实连接与建图

启动本机 Neo4j Desktop 的数据库实例（或已部署的 Neo4j 服务）。如果不是默认端口，使用实例实际 Bolt 地址。仅在项目专用、空的数据库中导入；不要执行清库命令。若已有 Week2 图谱，直接先校验。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

填写：

```ini
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=填写你自己数据库的真实密码
NEO4J_DATABASE=neo4j
ORDER_AS_OF=2026-11-28
VISION_PROVIDER=disabled
```

密码保存在本机 `.env`，不要提交。使用实际配置替换示例；如果使用旧 .env，必须确认本终端的环境变量没有覆盖它。

首次在项目专用空库导入：

```powershell
python -X utf8 -m graph.week2.seed.check_seed
python -X utf8 -m deploy.init_data --snapshot week2
```

验证（不写入数据库）：

```powershell
python -X utf8 -m graph.week2.verify_week2 --env-file .env --json logs/manual/neo4j_verify.json
```

原始 Week2 数据预期 38 个项目节点、33 条项目关系。若已有同名但非项目标签的节点，导入工具可能拒绝写入；请使用独立空库/实例或先核验已有图谱，不要为了通过而清除未知数据。

## 4. 独立演示真实 A 模块（无模型、无标签缓存）

首先检索商品 P001 的窗口，不提供破损标签：

```powershell
python -X utf8 -m orchestrator.a_path_probe --product-id P001 --signed-days 6 --out logs/manual/neo4j_base.json
```

预期 3 跳 Product → Category → Rule → Window，rule_evidence=null。输出中的 `query_meta.source=neo4j-a3`、`adapter=graph.week2.retrieval.retrieve`、`executed` 查询模板及返回行是实际调用证据。实际返回以本机数据库为准。

其次显式给 A 检索参数（不是模型返回，也不声称识别了图片）：

```powershell
python -X utf8 -m orchestrator.a_path_probe --product-id P001 --damage-type 裂痕 --signed-days 6 --out logs/manual/neo4j_crack.json
```

在原始 Week2 数据下预期 4 跳，R1，S_R1_crack 标准；这证明 A 查询真实可用，而不是证明图片具有该破损。

## 5. 启用真实 Neo4j 专项及总测试

```powershell
$env:VISION_PROVIDER = 'disabled'
$env:RUN_NEO4J_TESTS = '1'
python -X utf8 -m pytest tests/test_decide.py -k test_strict_decide_with_neo4j_evidence -v -s
python -X utf8 tests/test_all.py
```

Neo4j 专项会执行真实查询、验证三条图谱规则与 CSV 一致；然后在单独节点测试中显式给出标签和严重程度条件，调用原始 graph_retrieve / order_query / decide，要求规则证据与路径一致，严格裁决因为文字阈值无法确认而转人工。真实数据库连接失败时测试应 FAILED，而不是回退 CSV。不开启该环境变量时，Neo4j 专项 SKIPPED，不能视为真实调用通过。

如果全部本机依赖及数据库正常，当前 71 个测试用例预期 70 passed、1 skipped（正式 Gold）。这只是预期，不是已在用户 Windows 上验证的结果。总测试的 pytest 退出码为 0 不代表 skipped 已通过。

## 6. 实际五节点异常演示（同一真实 LangGraph 引擎）

使用现有 B 样例图，但不使用其标签，不调用模型。每次清空单独演示轨迹：

```powershell
& {
    $ErrorActionPreference='Stop'
    New-Item -ItemType Directory -Force logs/manual | Out-Null
    $trace='logs/manual/trace_demo_e04.jsonl'
    if (Test-Path $trace) { Clear-Content $trace }
    python -X utf8 -m orchestrator.demo_e2e --mode vision-unavailable --snapshot week2 --as-of 2026-11-28 --image vision/samples/sample_crack.jpg --query '订单号 O20261125001，申请退换' --task-id demo_e04 --trace $trace
    if ($LASTEXITCODE -ne 0) { throw '运行失败' }
    Get-Content $trace -Encoding UTF8 | ForEach-Object {$_ | ConvertFrom-Json} | Format-Table seq,node,status,skipped,error -AutoSize
    python -X utf8 -m orchestrator.replay --trace $trace --out logs/manual/replay_demo_e04.json
    if ($LASTEXITCODE -ne 0) { throw '重放失败' }
}
```

这里 `image_result=null`、`model=null`、`error=E04`、`decision=需人工`；图谱及订单节点记录 skipped，seq 1..5 连续。实际真实 Neo4j 已连接时，可以使用 `--mode real` 代替 `vision-unavailable`，并保留 `VISION_PROVIDER=disabled`；它会建立真实连接，但上游 E04 仍导致图谱业务节点跳过。真正的 Cypher 调用证据来自第 4/5 节。缺图 E01 演示将 image 改为不存在的路径即可。

如需 API 演示，已将部署模板缺省设置为 real/disabled；使用旧 `.env`/Docker 配置时需显式设置 `CHAT_TOOL_MODE=real`、`GRAPH_SEED_VERSION=week2`、`VISION_PROVIDER=disabled` 及订单基准日。API 需另安装 api/requirements.txt，未在本次环境执行 API 服务测试。

## 7. 正式 Gold 预检与后续恢复

```powershell
python -X utf8 -m orchestrator.preflight --as-of 2026-11-28 --out logs/manual/preflight.json
```

当前会返回非零退出码 2（输入未就绪），不表示崩溃。日后需取得对应20张原图、对应真实订单/基准日、独立标注与经过验收的视觉模型，补齐真实缓存，并会签阈值、成因、空证据与超窗裁决口径。只有模型确认可靠后才配置 `VISION_PROVIDER=ark`，以及真实 API Key、模型 ID、必要时规范模型名称。若换其他真实模型，需适配七字段并重新校准/评测，不允许把置信度或规则描述当成真实观测。正式评测入口仍保留：

```powershell
python -X utf8 -m orchestrator.evaluate --tasks eval/tasks.json --as-of 2026-11-28 --cache vision/cache/labels.json --out logs/manual/formal_eval
```

仅当预检就绪后执行。任何图片、订单或标签均不得从 Gold 倒填。

## 8. 本次交付前实际验证

当前 Linux 容器缺少 LangGraph 与 Neo4j 驱动/服务；实际独立 pytest 为 65 passed, 6 skipped；内部旧回归入口 9 passed, 1 skipped。E01/E04 各自实际通过显式 offline-diagnostic 五节点轨迹与双重放，并保留证据于 logs/final_sandbox；不是 Windows LangGraph 或 Neo4j 实测。当前 Mock 专项 4/4 通过（包括原 3 项）。测试与文档应如实标记正式 Gold 未验收，不得声称整个项目全部达标。
