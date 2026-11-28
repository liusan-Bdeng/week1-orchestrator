# C 接入 A 第一周工程：修改记录与会签边界

## 来源与实现

- 输入：`week1_A.zip` 的 `graph/schema.cypher`、`graph/neo4j_schema.md`、`graph/queries/q_rule_1..3.cypher`、`query_notes.md`、`graph/seed/*.csv`、`init_graph.py`、`confirm_list.md` C-01～C-08 与 D-07；C 输入为 `week1_orchestrator_v1_fixed(1).zip` 的现有源码。
- A 的 graph/ 文件15个原样复制，sha256 见 a_source_sha256.txt；不复制 A 的 .env、含口令的根目录说明或截图。C 的 .env.example 保留占位。冻结契约不改；不新增第16字段。

| 文件 | 适配 |
|---|---|
| tools/graph_tool.py | 按 A 三条真实查询各自的参数调用；q1只传 product_id，q2/q3传 product_id+damage_type；同一只读事务交叉验证窗口与标准；最终原样透传 q3 唯一行，保留3跳，空行E02；多候选不擅自拼接 |
| tools/a_rule_reader.py | 新增只读参数化 Cypher，按照 Product→Category→Rule→Window 和 Rule→Standard 精确匹配所有节点 ID，返回真实属性；不改 A-3 四字段 |
| tools/a_seed.py | A CSV 查询语义诊断；A orders.csv 五字段原样保留，产品表关联 category_id，显式参考日计算 signed_days |
| nodes/intent_route.py / graph.py | 仅订单号时用 A 订单索引解析商品ID，提前读取的仅商品身份，不提前获取签收天数；显式商品候选优先，第四节点核对订单商品一致性；待 D/F 确认 |
| nodes/decide.py / nodes/a_decision.py | 支持 A 自然语言 threshold，不当成 severity 数字；保留图谱决定、窗口和文字标准；缺证据默认需人工；旧 Mock 数字策略隔离 |
| tools/factory.py / contracts.py | 分离 mock、a-seed、a-neo4j、real；增加明确参考日、商品解析和演示策略配置 |
| trace.py | 记录商品映射、真实图谱查询参数与返回、读取到的证据；标注工具模式和演示策略；摘要排除 raw_json/buyer_id；State 仍15字段 |
| demo_e2e.py / generate_acceptance.py | 增加 A 模式与参数、生成独立验收目录 |
| tests/test_a_integration.py | A 订单、路径、日期边界、标准未命中、异常、精确详情查询模拟驱动及可选真实 Neo4j 测试 |

## 实际数据（A orders.csv + products.csv + rules/windows/standards.csv）

| order_id | product_id | category_id | signed_date | 参考日11/28签收天数 | rule_id | 窗口 | 规则结论 |
|---|---|---|---|---:|---|---:|---|
| O20261125001 | P001 | C_MOBILE | 2026-11-22 | 6 | R1 | 7 | 可退换 |
| O20261125002 | P005 | C_APPLIANCE | 2026-11-15 | 13 | R2 | 15 | 需人工 |
| O20261125003 | P007 | C_CLOTHING | 2026-11-25 | 3 | R3 | 7 | 不可退换 |

A 有5个品类、10商品、3规则、3窗口、9标准、3可选订单。P003/P004/P009/P010 无规则，按 E02；不擅自补规则。路径四跳为证据访问顺序，第四条 HasStandard 起点是 Rule，不是 Window。

## 尚未冻结的口径（不能当正式规则）

1. A 原 threshold 是文字，如 R1 裂痕“长度≥5mm 或影响显示”，B 的标签和 severity 无法证明长度、功能及人为原因。A 的 R3 污渍标准 is_non_human=false 不是自动排除整个规则的理由；Rule.decision 已是不可退换。默认保守转人工。显式 --a-demo-policy 仅用于标签级演示，理由包含假设，需 A/D/F 会签。不能将该开关作为正式 gold 通过的手段。超窗、无明显破损均不擅自判不可退换。
2. A query_notes 对标准未覆盖建议人工且不写 E02；本实现有效3跳保留路径、读取窗口后人工且 error=null，0行 E02。单凭3跳不能区分标签不适用或多跳断裂，交 D 根据 gold 和 trace 归因。异常阶段技术故障临时错误码沿用原 C 方案。
3. A C-07 的五个订单字段之外，C 提议在 order_info 内增加 category_id/signed_days/as_of_date，参考日明确、当天0天、边界含第7天；这不是新增 State 顶层字段。D/F 需批准订单内部结构与起算日。
4. 当前 A 图谱查询中的多规则优先级方向未冻结，多个不同候选路径转人工；不自动选择第一行或合并证据。三条查询交叉校验失败 E02。
5. A 建议缺规则时直接写 decision，冻结 v1.0 的节点职责优先：C 在 graph_retrieve 写 E02，最后 decide 写需人工；日志保留5行与跳过信息。C-3 与异常短路口径仍需 D/F 确认。
6. 规则详情只读补充查询是 C 的实现，不是 A 已交付的第4条正式模板；需 A 核对字段和真实查询结果。没有 B、D 数据时不声明 C-4 已完成。

## 验证

`logs/pytest_result.txt`：82通过、3跳过。模拟驱动实际读取 A 的三个查询文件并测试参数和属性，未运行 Neo4j 查询引擎。`logs/a_seed_diagnostic/check_seed.txt`：A 种子校验10项通过；`demo_outputs.txt` 是 A CSV + 文件名模拟视觉 + 普通 Python 串行的实测，演示策略启用，三种结论齐全；`trace_check.txt`：3次15行通过，2次耗时误差超20%，没有调整原始测量。Windows 本地需运行真实 LangGraph、Neo4j 后再生成正式日志。
