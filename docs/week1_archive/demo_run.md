# C-4 最小端到端运行记录 · 1.0

负责人：刘昕沅（C）｜周次：W1｜记录日期：2026-11-28

**状态：模拟及 A 种子数据演示通过，正式 C-4 待联调。**

## 1. 运行方式与实际结果

运行入口 `orchestrator/demo_e2e.py`，从工程根目录用 `python -m orchestrator.demo_e2e` 调用。以下为本人上传的 Windows PowerShell 原始终端文本节选，保留运行警告、节点顺序、输出及耗时；非重新执行或截图。

| 案例 | 模式 | decision | rule_ids | hops | error |
|---|---|---|---|---|---|
| 裂痕 / O20261125001 | a-seed + 演示假设 | 可退换 | R1 | 4 | null |
| 污渍 / O20261125003 | a-seed + 演示假设 | 不可退换 | R3 | 4 | null |
| 不存在的图片 | a-seed | 需人工 | [] | 0 | E01 |

### 案例一：可退换（完整输出）

```text
(.venv) PS D:\Agent\小组项目\week1_orchestrator_integrated> python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/crack.png --query "订单号 O20261125001，申请退换"
D:\Agent\小组项目\week1_orchestrator_integrated\.venv\Lib\site-packages\langgraph\cache\base\__init__.py:8: LangChainPendingDeprecationWarning: The default value of `allowed_objects` will change in a future version. Pass an explicit value (e.g., allowed_objects='messages' or allowed_objects='core') to suppress this warning.
  from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
engine: LangGraph; mode: a-seed; a_demo_policy: True
[1] image_understand ok 34 ms
[2] intent_route ok 0 ms
[3] graph_retrieve ok 1 ms
[4] order_query ok 0 ms
[5] decide ok 2 ms
decision: "可退换"
rule_ids: ["R1"]
hops: 4
reason: "规则 R1，签收 6 天，窗口 7 天；视觉标签：裂痕；标准描述：长度≥5mm 或影响显示；图谱标准 is_non_human=true；【演示假设，待 A/D/F 会签】标签命中暂视作标准匹配，未验证文字阈值或实际成因；读取图谱规则结论：可退换。"
error: null
run_id: 2aff8b7dd7c04d6cbe01b67864b55188
total_ms: 55
```

### 案例二：不可退换（完整输出）

```text
(.venv) PS D:\Agent\小组项目\week1_orchestrator_integrated> python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --a-demo-policy --image orchestrator/fixtures/images/stain.png --query "订单号 O20261125003，申请退换"
D:\Agent\小组项目\week1_orchestrator_integrated\.venv\Lib\site-packages\langgraph\cache\base\__init__.py:8: LangChainPendingDeprecationWarning: The default value of `allowed_objects` will change in a future version. Pass an explicit value (e.g., allowed_objects='messages' or allowed_objects='core') to suppress this warning.
  from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
engine: LangGraph; mode: a-seed; a_demo_policy: True
[1] image_understand ok 33 ms
[2] intent_route ok 0 ms
[3] graph_retrieve ok 0 ms
[4] order_query ok 0 ms
[5] decide ok 2 ms
decision: "不可退换"
rule_ids: ["R3"]
hops: 4
reason: "规则 R3，签收 3 天，窗口 7 天；视觉标签：污渍；标准描述：油渍颜料等外部污染视为人为；图谱标准 is_non_human=false；【演示假设，待 A/D/F 会签】标签命中暂视作标准匹配，未验证文字阈值或实际成因；读取图谱规则结论：不可退换。"
error: null
run_id: d52f26849eb74e7088f84dc7a29dd381
total_ms: 55
```

### 案例三：异常图片（完整输出）

```text
(.venv) PS D:\Agent\小组项目\week1_orchestrator_integrated> python -m orchestrator.demo_e2e --mode a-seed --as-of 2026-11-28 --image orchestrator/fixtures/images/not_exists.png --query "订单号 O20261125001，申请退换"
D:\Agent\小组项目\week1_orchestrator_integrated\.venv\Lib\site-packages\langgraph\cache\base\__init__.py:8: LangChainPendingDeprecationWarning: The default value of `allowed_objects` will change in a future version. Pass an explicit value (e.g., allowed_objects='messages' or allowed_objects='core') to suppress this warning.
  from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
engine: LangGraph; mode: a-seed; a_demo_policy: False
[1] image_understand error 1 ms
[2] intent_route error 0 ms
[3] graph_retrieve error 0 ms (skipped)
[4] order_query error 0 ms (skipped)
[5] decide error 0 ms
decision: "需人工"
rule_ids: []
hops: 0
reason: "图片无法读取，请重新上传图片"
error: "E01"
run_id: ff7e1c33526e44bd9b44edf79afbb550
total_ms: 16
```

## 2. 正式验收限制与下一步

- `a-seed` 使用 A 原始 CSV 的查询语义模拟，视觉仍为 Mock。前两例显式启用 `--a-demo-policy`，标签命中暂视作标准匹配，未验证文字阈值和真实成因。不是 D 的 gold_answer 正式验收。
- `a-neo4j` 真实图谱尝试因 `KeyError: 'NEO4J_URI'` 未能启动；需 A/E 提供真实数据库及配置。已安装 Neo4j 驱动不等于已连接数据库。
- B 的真实 `recognize()`、D 的两条固定任务、实际图片、订单事实、参考日期及 gold_answer 尚未提供。
- 正式验收需使用真实 A 的三条 Cypher 与 B 的识别工具，核对 decision、rule_ids、hops、reason、error 和 D 的标注。未经 A/D/F 会签不得将演示假设作为正式业务结论。

正式运行命令模板（替换所有中文占位内容后执行）：

```powershell
python -m orchestrator.demo_e2e --mode real --as-of "D确认参考日期" --task-id "D任务ID" --image "D图片路径" --query "D原始query" --trace logs/real_trace.jsonl
```

如需新增订单，通过 `--orders 路径.csv` 指定 A 表头格式的 CSV。B 默认入口 `vision.damage_detector:recognize`；如需调整可使用 `--recognizer module:function`。连接参数写入本地 `.env`，勿提交密码。

正式两例完整输出和 gold 比较待补；不提前填写通过。
