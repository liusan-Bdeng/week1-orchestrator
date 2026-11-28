# Cypher 查询模板说明（第 1 周 A-3）

> **角色代号说明**（对应《分工说明总览表_调整版》）：**A** 图谱与数据工程 ｜ **B** 多模态感知 ｜ **C** 编排与工具层 ｜ **D** 评测与归因 ｜ **E** 部署与可观测性 ｜ **F** 集成与交付（D、F 为同一人）；**组长** 为分工表外的统筹角色。全文以代号指代成员。

**契约基准**：《接口契约文档 v1.0》（D，2026-11-29 冻结）§3 state 字段表、§3.1 跳数口径。
三个查询文件的返回**逐字对齐**契约，落地为：

| 字段 | 契约类型 | 本实现 | 说明 |
| --- | --- | --- | --- |
| `path_nodes` | `array<string>` | `["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1"]` | 元素格式 `Type:id`，契约 §3 示例格式 |
| `path_rels` | `array<string>` | `["BelongsTo", "AppliesTo", "HasWindow"]` | 关系类型名，长度 = `len(path_nodes) - 1` |
| `hops` | `int`，只允许 3 或 4 | `3` / `4` | 与 `path_nodes` 满足 `节点数 = hops + 1` |
| `rule_ids` | `array<string>`，升序 | `["R1"]` | 单行单规则，已按 `rule_id` 升序 |

不加嵌套、不改名、不返回 `path` / `relations` / `rules` 等别名；也不往 state 里塞契约之外的新字段。

## 1. 三个文件的分工

| 文件 | 用途 | 参数 | 跳数 | 节点数 |
| --- | --- | --- | --- | --- |
| `q_rule_1.cypher` | 时间窗口判定：签收天数是否落在窗口内 | `product_id` | 3 | 4 |
| `q_rule_2.cypher` | 破损标准判定：该破损类型是否被规则覆盖、是否非人为 | `product_id`、`damage_type`（可空） | 4 | 5 |
| `q_rule_3.cypher` | 完整证据链：窗口 + 全部标准一次取回，用于裁决与"多跳断裂"取证 | `product_id`、`damage_type`（可空） | 3 或 4 | 4 或 5 |

三条规则 R1（手机）/ R2（家电）/ R3（服饰）都被覆盖：查询通过 `Category-[:AppliesTo]->Rule` 定位规则，不硬编码商品 ID，也不硬编码规则 ID。

## 2. 在 Neo4j Browser 里怎么跑

```cypher
:param product_id => 'P001'
:param damage_type => '裂痕'
```

粘贴查询文件全文执行。`damage_type` 只在 q2 / q3 用到；传 `null` 表示"不按破损类型过滤，展开该规则全部标准"。

## 3. 真实输出（本机 Neo4j 5.26.34 community 实跑，2026-11-28）

### 3.1 `q_rule_1.cypher`，参数 `product_id = 'P001'`（手机 → R1，7 天窗口）

```json
[
  {
    "path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1"],
    "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"],
    "hops": 3,
    "rule_ids": ["R1"]
  }
]
```

### 3.2 `q_rule_2.cypher`，参数 `product_id = 'P001'`、`damage_type = '裂痕'`（4 跳，含标准）

```json
[
  {
    "path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1", "Standard:S_R1_crack"],
    "path_rels": ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
    "hops": 4,
    "rule_ids": ["R1"]
  }
]
```

### 3.3 `q_rule_3.cypher`，参数 `product_id = 'P007'`、`damage_type = '污渍'`（服饰 → R3，不可退换）

```json
[
  {
    "path_nodes": ["Product:P007", "Category:C_CLOTHING", "Rule:R3", "Window:W_R3", "Standard:S_R3_stain"],
    "path_rels": ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
    "hops": 4,
    "rule_ids": ["R3"]
  }
]
```

> 以上为驱动实际返回，仅把 JSON 排版压成单行数组；键名、类型、顺序不变。

## 4. 空结果与异常行为（对齐契约 §5 错误码）

| 输入 | 实际行为 | 与契约的对应 |
| --- | --- | --- |
| `product_id = 'P999'`（不存在） | 返回 **0 行**，不抛异常 | C 的 `graph_retrieve` 写 `error = E02`，四字段给 `[]` / `0` |
| `product_id = 'P003'`（C_DIGITAL 无规则） | 返回 **0 行** | 同上，E02「无匹配规则」 |
| `q_rule_2` + `damage_type = '污渍'`（R1 不覆盖污渍） | 返回 **0 行** | 无标准可匹配，若商品有规则则属"标准未命中"，裁决转 `需人工`，不写 E02 |
| `q_rule_3` + `damage_type` 未命中 | 返回 **hops=3** 的窗口行（无 Standard 节点） | 用于标记"标准缺失"，供 D 归因"多跳断裂" |
| 规则存在但缺窗口（人为删边） | `q_rule_1` / `q_rule_3` 返回 **0 行**，`init_graph.py --verify-only` 报规则缺口 | 即"多跳断裂"的判据 |

契约 §5 约定"`error` 非空时 `decision` 一律为 `需人工`"，本层只负责给空结果，映射由 C 负责。

## 5. 跳数口径（契约 §3.1，已冻结）

| 路径 | hops | 本实现 |
| --- | --- | --- |
| 商品 → 品类 → 规则 → 时间窗口 | **3** | `q_rule_1`（`length(path)`） |
| 商品 → 品类 → 规则 → 破损标准（不取窗口） | **3** | 未单独实现（会少一条窗口证据，裁决不用） |
| 商品 → 品类 → 规则 → 窗口 → 破损标准 | **4** | `q_rule_2`、`q_rule_3` 命中标准时 |

- 不变量：`节点数 = hops + 1`、`len(path_rels) = hops`，三个文件均满足（脚本断言过）。
- 第 4 跳 `HasStandard` 的起点是 `Rule`,不是 `Window`;`path_nodes` 是**访问顺序**。这一点已由契约 §3.1 第 3 行确认，此前在 `neo4j_schema.md §7` 列的“4 跳待确认”关闭。
- `Standard` 的 `standard_id` 形如 `S_<rule_id>_<damage_slug>`，slug 与破损类型一一对应（`crack`/`stain`/`missing`/`package`/`none`），因此裁决层可从字符串反解出破损类型。

## 6. 把路径打印成 `A-[r]->B`

查询本身只返回结构化四字段；需要人读的链路时，追加下面这段（不改返回契约）：

```cypher
MATCH path = (p:Product {product_id: $product_id})
             -[:BelongsTo]->(c:Category)-[:AppliesTo]->(r:Rule)-[:HasWindow]->(w:Window)
WITH nodes(path) AS ns, relationships(path) AS rs
RETURN reduce(s = ns[0].name, i IN range(0, size(rs) - 1) |
         s + ' -[:' + type(rs[i]) + ']-> ' + ns[i + 1].name) AS chain
```

输出示例：

```
星海 X1 5G 手机 -[:BelongsTo]-> 手机数码 -[:AppliesTo]-> 手机非人为破损退换 -[:HasWindow]-> W_R1
```

同样的渲染逻辑已内置在 `graph/init_graph.py` 的 `render_chain()`，报告第 5 节直接用它的输出。

## 7. 程序调用（C 的 `graph_retrieve` 接入方式）

```python
from neo4j import GraphDatabase

QUERY = open("graph/queries/q_rule_3.cypher", encoding="utf-8").read()

with GraphDatabase.driver(uri, auth=(user, password)) as driver:
    with driver.session(database="neo4j") as session:
        rows = [r.data() for r in session.run(QUERY, product_id="P001", damage_type="裂痕")]

if not rows:                      # 无规则/商品不存在 → E02
    state.update(path_nodes=[], path_rels=[], hops=0, rule_ids=[], error=E02)
else:
    state.update(**rows[0])       # 四个键与 state 字段同名同类型，直接透传
```

`rows` 的每个元素就是 `{path_nodes, path_rels, hops, rule_ids}`，与契约 §3、C-2 的 `state.py` 同名同类型，无需二次改名或展开。

## 8. 实测记录（2026-11-28，Neo4j 5.26.34 community）

| # | 查询 | 参数 | 行数 | hops | 说明 |
| --- | --- | --- | --- | --- | --- |
| 1 | q_rule_1 | P001 | 1 | [3] | R1，7 天窗口 |
| 2 | q_rule_1 | P005 | 1 | [3] | R2，15 天窗口 |
| 3 | q_rule_1 | P007 | 1 | [3] | R3，7 天窗口 |
| 4 | q_rule_1 | P003 | 0 | [] | 无规则 → E02 |
| 5 | q_rule_1 | P999 | 0 | [] | 商品不存在 → E02 |
| 6 | q_rule_2 | P001 + 裂痕 | 1 | [4] | 标准命中，非人为 |
| 7 | q_rule_2 | P001 + 污渍 | 0 | [] | R1 不含污渍标准 |
| 8 | q_rule_3 | P007 + 污渍 | 1 | [4] | 服饰污渍 → 不可退换 |
| 9 | q_rule_3 | P007 + null | 2 | [4, 4] | 展开 R3 两条标准 |
| 10 | q_rule_3 | P002 + null | 4 | [4, 4, 4, 4] | 展开 R1 四条标准 |
| 11 | q_rule_3 | P001 连跑两次 | 4 / 4 | — | 结果完全一致（按 rule_id、damage_type 排序） |

脚本级断言：四字段齐全、元素均为 `str` 且含 `:`、`len(path_rels) == len(path_nodes) - 1 == hops`，10 组用例全部通过。

## 9. 契约 v1.0 覆盖不到的一点（建议 v1.1 补）

裁决节点 `decide` 需要判断"这个破损类型是否属非人为"，但契约 §3 的四个字段里没有 `is_non_human` / `threshold`：

- `path_nodes` 只有 `Standard:S_R1_crack` 这样的字符串，`damage_type` 可从 slug 反解，**`is_non_human` 反解不出来**；
- `rule_ids` 只到规则级，`Rule.decision`（可退换/不可退换/需人工）是"条件全满足后"的结论，不能替代标准判定。

两种补法，任选其一，需D在 v1.1 定：

| 方案 | 做法 | 代价 |
| --- | --- | --- |
| A（推荐） | 增加第 16 字段 `rule_evidence: {window_days, damage_type, is_non_human, threshold}`，由 A 写入 | 改契约一行 + C 的 `state.py` 加字段；裁决可完全数据驱动，不硬编码 |
| B（零改契约） | `standard_id` 生成时带标记，如 `S_R1_crack_nh1` | 不动契约，但让主键承担语义；已有数据需重灌，且 `nh1` 可读性差 |

在 v1.1 定稿前，`decide` 只能按 `rule_ids` + `damage_types` 做粗判，R1 的"人为破损不该可退换"这一条会判不准——这是本周已知缺口，已在自查表"未完成"里记录。
