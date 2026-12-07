# 第一周 C 编排与工具层 — A 图谱接入版

以冻结 `docs/interface_v1.md` 为准，基于 C 上传的 v1.0 fixed 工程，适配 A 上传 `week1_A.zip`。保持严格15字段 State、五节点时序和独立 Trace。A 的 `graph/` 15个源文件原样保留，校验哈希见 `docs/a_source_sha256.txt`。不包含 A 的 `.env`、演示口令或含口令的文档。

## 1. 安装（Windows PowerShell，在项目根目录）

已有可用的 Python 3.11 虚拟环境时可直接使用其 python.exe；新建环境时：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r orchestrator/requirements.txt -i https://pypi.org/simple
python -m pip check
python -m pytest orchestrator/tests -q
python graph/seed/check_seed.py
```

A 的校验脚本可用标准库回退；如需 pandas，安装 `graph/requirements.txt`。

## 2. 四种运行模式

| `--mode` | 图谱 | 视觉 | 订单 |
|---|---|---|---|
| mock（默认） | 旧 C Mock 路径 | 文件名 Mock | 旧 C Mock JSON |
| a-seed | A 原始 CSV 的查询语义模拟 | 文件名 Mock | A 订单 CSV |
| a-neo4j | A 三条原始 Cypher + 真实 Neo4j 属性读取 | 文件名 Mock | A 订单 CSV |
| real | 同 a-neo4j | B 实际 recognize | A 订单 CSV 或 D 确认的同结构 CSV |

默认均使用真实 LangGraph；仅 `mock`/`a-seed` 可显式加 `--offline-diagnostic`。不自动降级为 Mock。A 模式必须给 `--as-of YYYY-MM-DD`，签收天数按日期差计算。`--a-demo-policy` 是待会签的演示假设：标签命中暂视为文字标准匹配。**不加该参数默认保守，不能凭标签证明物理阈值及成因。** R1/R3 的演示输出不能冒充真实业务结论或 D gold。超窗没有 A 明确结论，转人工；有效3跳窗口保留，转人工（无规则才 E02）。

## 3. 无 Neo4j 时先跑 A 数据（有 LangGraph）

```powershell
python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125001，申请退换"
python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/stain.png --query "订单号 O20261125003，申请退换"
python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125002，申请退换"
```

参考日期 11月28日：P001/R1/6天/7天窗口；P005/R2/13天/15天窗口；P007/R3/3天/7天窗口。两笔正负演示需要上述显式假设。

## 4. 接入 A 的真实 Neo4j（不需要等待 B）

先启动本地或 E 提供的已授权 Neo4j 5.26 Community。复制 `.env.example` 为 `.env`，填实际连接参数及自己的密码（不提交）。A 已灌数的库只需验证。若在专用空演示数据库首次建图，运行 A 原始脚本（默认非 reset）。

```powershell
Copy-Item .env.example .env  # 仅在尚无 .env 时执行；然后填写实际配置
python graph/init_graph.py
python graph/init_graph.py --verify-only
python -m orchestrator.demo_e2e --mode a-neo4j --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125001，申请退换" --trace logs/a_neo4j_trace.jsonl
python -m orchestrator.demo_e2e --mode a-neo4j --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/stain.png --query "订单号 O20261125003，申请退换" --trace logs/a_neo4j_trace.jsonl
$env:RUN_LIVE_NEO4J = "1"
python -m pytest orchestrator/tests/test_a_integration.py -k live_neo4j -v
Remove-Item Env:RUN_LIVE_NEO4J
```

不要在共享库运行 `--reset`，它会删除该库中六种项目标签的节点。已有 `.env` 时不覆盖。默认读取器 `orchestrator.tools.a_rule_reader:read_rule_details` 已依据 A Schema 实现，不再需要 A 另写函数。可用 `--rule-reader` 覆盖，必须满足同一证据绑定结构。

## 5. 三次实测轨迹

```powershell
python -m orchestrator.generate_acceptance --mode a-neo4j --as-of 2026-11-28 --a-demo-policy --out logs/a_neo4j_acceptance
python -m orchestrator.check_trace --trace logs/a_neo4j_acceptance/trace_sample.jsonl --summary logs/a_neo4j_acceptance/run_summary.json
```

生成真实 LangGraph Mermaid、15行轨迹、汇总和输出。该模式仍是 Mock 视觉，不算正式 C-4。`--mode a-seed` 也可生成 CSV 诊断记录。旧 C Mock 验收可用 `python -m orchestrator.generate_acceptance --out logs/mock_acceptance`。不要混合不同模式日志。

## 6. B/D 就绪后正式 C-4

将 B 的 `vision/` 放到根目录，安装其依赖，填写 B 的配置；采用 D 确认的 query、task_id、图片与订单事实。若需要新增订单，按 A CSV 表头另建文件，用 `--orders` 指定；不要改 A 原始种子。`--mode real --as-of <参考日期> --image <图片> --query <诉求> --task-id <D任务ID>`。默认保守裁决，演示假设仅在 A/D/F 明确同意并记录后用于正式验收。详细见 `docs/demo_run.md`。

## 7. 验证状态

本包执行 `pytest`：82 passed, 3 skipped（两个 LangGraph 测试因当前环境未安装框架而跳过，一个真实 Neo4j 测试未启用）。A 原始种子校验10/10通过；A CSV离线诊断3次15行结构通过，2次耗时误差未达20%要求。真实 Neo4j、B视觉及 D gold 比对仍未实测。本包没有伪造真实联调证据。详见 `docs/a_integration.md`、`logs/a_seed_diagnostic/`。

## 8. 交付版 1.1 / 本机补充记录（2026-11-28）

本版在此前 C v1.0 fixed 上增加 A 图谱适配功能，未改变冻结 State 接口版本 v1.0；本次归档没有进一步修改业务源码。历史生成环境测试记录仍保留，不是本人最新本机结果。

本人上传的本机终端记录：`logs/local_terminal_20261128.txt`，84 passed、1 skipped、1 warning；五节点及 Mermaid 正常。真实 LangGraph Mock 3次15行结构 PASS，耗时误差35.56%、81.82%、90.91%，均 FAIL；真实 Neo4j 缺 NEO4J_URI。本人原始 JSONL/summary、实际截图、真实 B 与 D gold 尚未提供。`logs/a_seed_diagnostic/`、`logs/offline_diagnostic/` 为历史离线诊断，不能替代本机原始日志。详见最新 `docs/demo_run.md` 与个人自查表。

Windows 中文依赖文件可使用 `python -X utf8 -m pip install -r requirements.txt`；安装 A 额外依赖可使用 `python -X utf8 -m pip install -r graph/requirements.txt`。
