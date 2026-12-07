# A 侧回复 C（第 2 周对接）

> 对应 C 在 `C模块给A模块对接内容.txt` 里提的三件事：最新查询/说明/订单、`rule_evidence` 口径、三个裁决问题。
> 交付目录：`work2/pi/`；接口基准：v1.1 §3 / §4.3 / §8.1。

## 1. 你需要的文件（已就位）

| 你要的 | A 侧文件 | 说明 |
| --- | --- | --- |
| 第二周最新版 Cypher | `graph/queries/q_rule_1..3.cypher` + `q_window.cypher` + `q_evidence.cypher` | 主查询仍只返回四字段，字段名不变 |
| query_notes | `graph/queries/query_notes.md` | 含真实输出、空结果语义、`signed_days` 对 3/4 跳的影响 |
| 图谱规则 | `graph/seed/rules.csv`、`windows.csv`、`standards.csv` | 未改口径；R1/R2/R3 三套 |
| 10 笔 orders | `graph/seed/orders.csv` | 新增 `pay_time`（ISO 8601 含 `+08:00`），原 3 笔订单 ID/商品/签收日不变 |
| 可直接调用的检索节点 | `graph/retrieval.py` | `retrieve()` 返回 7 键；`graph_retrieve(state)` 是 state 入参出参版本 |

## 2. 字段与返回格式（和你的 `validate_path` 对齐）

`retrieve()` 返回 7 个键，没有多余字段：

```json
{
  "path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1", "Standard:S_R1_crack"],
  "path_rels": ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
  "hops": 4,
  "rule_ids": ["R1"],
  "category_id": "C_MOBILE",
  "rule_evidence": {
    "standard_id": "S_R1_crack",
    "damage_type": "裂痕",
    "is_non_human": true,
    "threshold": "长度≥5mm 或影响显示"
  },
  "error": null
}
```

- `hops` 只 3/4；空结果 0，且四字段 `[]/0`、`category_id` 与 `rule_evidence` 为 `null`、`error="E02"`。
- `rule_ids` 升序；同一输入两次结果一致。
- `rule_evidence` 只在 4 跳命中 Standard 时有值；3 跳（窗口外或标准未覆盖）为 `null`，不进路径、不影响 hops。
- **注意**：你的 `validate_path` 会把多余键判为不合法，而 `retrieve()` 多一个 `error` 键。
  直接喂给 `validate_path` 时请用 `retrieve_path()`（只返回 6 键，不含 error），
  或调用 `graph_retrieve(state)` 让 A 写 state；`retrieve()` 的 `error` 是给编排层写 `state["error"]` 用的。

## 3. 你问的三个问题

### 3.1 正式评测中，命中 Standard 节点是否可以直接认为满足 threshold？

**不能直接认为满足。** 命中 Standard 只表示“这条规则覆盖了该破损类型”，
`threshold` 是规则里的文字判定口径（如“长度≥5mm 或影响显示”），
视觉契约目前只给 `damage_types / severity / confidence / bbox`，无法证明实际长度或成因。

建议：

- 演示模式：按“标签命中 ≈ 标准匹配”处理，并在 reason 里显式标注“演示假设”；
- 严格模式：只要无法从视觉结果验证 `threshold`，就 `decision=需人工`（不猜“可退换/不可退换”）。
  你现在的 strict 4/12 与 demo 12/12 的差异，正是这个口径造成的，不是路径错。

### 3.2 `is_non_human` 是标准属性，还是已经确认的实际破损成因？

**是 Standard 的规则属性，不是本次实际成因的确认。**
它表示“该规则把这类破损视为非人为”，例如 `S_R1_crack.is_non_human=true`；
但它不能证明用户这台机器的裂痕不是自己摔的。
因此 `is_non_human=true` 只能作为规则证据的一部分，最终是否可退仍需窗口 + 阈值 + 证据链；
证据不足时按 v1.1 §8.1 转“需人工”。

### 3.3 超过窗口期时应该依据哪条规则裁决？

**第 2 周已按 D2-2 口径落地字段**：`Rule` 新增 `outside_window_decision`（3 条规则均为 **`不可退换`**），
`q_window.cypher` 一并返回 `days` 与 `outside_window_decision`。所以：

- A 侧：`signed_days > Window.days` 时返回 **3 跳窗口路径**（不取 Standard），`rule_ids` 照给；
- C 侧：`decide` 在窗口外直接取 `outside_window_decision`（= `不可退换`），**不要在代码里硬写**；
- 与 D2-1 的 t_004、t_015（窗口外 + `gold_answer=不可退换`）**完全一致，标注不需要改**。

**判定优先级（C 侧实现时必须按这个顺序）**：
1. `signed_days > window.days` → 取 `outside_window_decision`（当前 `不可退换`）；
2. 窗口内且 `rule_evidence` 非空 → 按标准判；
3. 窗口内且 `rule_evidence = null`（破损类型未被标准覆盖）→ `需人工`。
注意：`rule_evidence=null` 在"窗口外"和"标准未覆盖"两种情况下都会出现，不能一律当"需人工"。

## 4. 关于你现在的 12/12 路径一致与 strict 4/12

- 路径与 hops 12/12 一致，说明四字段、排序、空结果、`rule_evidence` 贯通没问题。
- strict 差异集中在“文字阈值/实际成因无法验证”，A 侧认同“转人工”的严格口径；
  第 2 周验收建议 demo 12/12 作为链路证据，strict 结果作为第 3 周“证据不足”分析素材。
- 如果 C 想让 A 直接按窗口外返回 3 跳，调用时把 `order_info.signed_days` 传给
  `graph_retrieve(state)` 即可；不传时 A 默认返回完整 4 跳（与你现在 12/12 的行为一致），不会破坏既有用例。

## 5. orders.csv 变化（请核对）

- 行数：3 → 10；列：`order_id, product_id, signed_date, pay_time, buyer_id, status`。
- 商品归属随 D2-1 对齐后调整：P001/P002 手机、P003/P004 家电、P005/P006 服饰、P007–P010 无规则（E02）。
- 原 3 笔保持不变：`O20261125001/P001/2026-11-22`、`O20261125002/P005/2026-11-15`、
  `O20261125003/P007/2026-11-25`，你的 smoke 用例（参考日 2026-11-28，签收 6/13/3 天）不受影响。
- 新增 `pay_time` 全部为 `+08:00` 的 ISO 8601，可直接填 `order_info.pay_time`。
- 10 笔覆盖 R1 7 天内/外、R2 15 天内/外、R3 7 天内/外（含 7 天、15 天边界），清单见
  `docs/graph_report.md` 第 5 节。

## 6. 一个需要你知道的冲突

**这个冲突已经按"以标注为准"关闭。** w2 中期 `tasks.json` 与 seed 是两套目录（P003/P004=家电、
P005/P006=服饰、`C_APPAREL`、`S_R1_pkg`），A2-6 核验 9 通过 / 11 不通过；经组长确认后 A 已把 seed
对齐标注：商品改名与归属（P003 空调、P004 洗衣机、P005 卫衣、P006 夹克）、品类 `C_CLOTHING`→`C_APPAREL`、
slug `package`→`pkg`、R1 补污渍标准、R3 补缺件标准、R2 只留"无明显破损"。

结果：`python eval/path_check.py` → **20/20 通过**，hops 分布 `4:8 / 3:8 / 0:4` 与 gold 完全一致。
副作用：结构节点由 30（9 标准）变为 28（7 标准），配合 10 笔订单后总规模 **38 节点 / 33 关系**；
C 的路径/订单用例以现图为准，订单覆盖见 `docs/graph_report.md` 第 5 节。
