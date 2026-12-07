# Cypher 查询模板与检索节点说明（第 2 周 A2-1，已按 D2-1 标注对齐）

> **角色代号**：A 图谱与数据工程 ｜ B 多模态感知 ｜ C 编排与工具层 ｜ D 评测与归因 ｜ E 部署与可观测性 ｜ F 集成与交付（D、F 同一人）；组长为分工表外统筹。
> 契约基准：《接口契约 v1.1》§3 / §3.1 / §4.3 / §8.1。

## 1. 文件与分工

| 文件 | 用途 | 参数 | 跳数 |
| --- | --- | --- | --- |
| `q_rule_1.cypher` | 商品→品类→规则→窗口（所有分支的基线） | `$product_id` | 3 |
| `q_rule_2.cypher` | 追加一个破损标准（窗口内命中时用） | `$product_id`、`$damage_type` | 4 |
| `q_rule_3.cypher` | 窗口 + 全部标准（无签收天数时用，3/4 自适应） | `$product_id`、`$damage_type`（可空） | 3 或 4 |
| `q_window.cypher` | 取窗口天数与**窗口外结论**（辅助） | `$rule_id` | 不参与路径 |
| `q_evidence.cypher` | 取 `rule_evidence` 四子字段（辅助） | `$rule_id`、`$damage_type` | 不参与路径 |

主查询只返回四字段（`path_nodes` / `path_rels` / `hops` / `rule_ids`）；窗口天数、`outside_window_decision`、标准明细由两个辅助查询单独取，不塞进四字段。

## 2. 编排层直接调用

```bash
python graph/retrieval.py --product-id P001 --damage-types 裂痕 --signed-days 3
python graph/retrieval.py --self-test
```

```python
from graph.retrieval import retrieve, retrieve_path, graph_retrieve

retrieve(product_id="P001", damage_types=["裂痕"], signed_days=3)
# → 7 键：path_nodes / path_rels / hops / rule_ids / category_id / rule_evidence / error
retrieve_path(...)      # 6 键（去掉 error），正好喂给 C 的 validate_path
graph_retrieve(state)   # 契约 §4.3，只写自己负责的字段
```

## 3. 真实输出（Neo4j 5.26.34 community + 7 条标准 + 10 笔订单，2026-12-06）

### 3.1 `retrieve("P001", ["裂痕"], signed_days=3)`：窗口内，4 跳

```json
{"path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1", "Standard:S_R1_crack"],
 "path_rels": ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
 "hops": 4, "rule_ids": ["R1"], "category_id": "C_MOBILE",
 "rule_evidence": {"standard_id": "S_R1_crack", "damage_type": "裂痕", "is_non_human": true, "threshold": "长度≥5mm 或影响显示"},
 "error": null}
```

### 3.2 `retrieve("P001", ["裂痕"], signed_days=9)`：窗口外（7 天），3 跳

```json
{"path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1"],
 "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"],
 "hops": 3, "rule_ids": ["R1"], "category_id": "C_MOBILE",
 "rule_evidence": null, "error": null}
```

窗口天数与窗口外结论：`q_window` → `{"days": 7, "outside_window_decision": "不可退换"}`。

### 3.3 `retrieve("P001", ["污渍"])`：R1 覆盖污渍（人为），4 跳 + `is_non_human=false`

```json
{"path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1", "Standard:S_R1_stain"],
 "path_rels": ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
 "hops": 4, "rule_ids": ["R1"], "category_id": "C_MOBILE",
 "rule_evidence": {"standard_id": "S_R1_stain", "damage_type": "污渍", "is_non_human": false, "threshold": "液体或外部污染视为人为"},
 "error": null}
```

### 3.4 `retrieve("P003", ["裂痕"])`：家电 R2 未定义裂痕标准 → 3 跳 + 证据 null（不是 E02）

```json
{"path_nodes": ["Product:P003", "Category:C_APPLIANCE", "Rule:R2", "Window:W_R2"],
 "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"],
 "hops": 3, "rule_ids": ["R2"], "category_id": "C_APPLIANCE",
 "rule_evidence": null, "error": null}
```

### 3.5 `retrieve("P999", ["裂痕"])`：商品不存在 → E02

```json
{"path_nodes": [], "path_rels": [], "hops": 0, "rule_ids": [],
 "category_id": null, "rule_evidence": null, "error": "E02"}
```

### 3.6 三条规则的代表商品（`q_rule_1` 原样输出）

```json
[{"path_nodes": ["Product:P001", "Category:C_MOBILE", "Rule:R1", "Window:W_R1"], "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"], "hops": 3, "rule_ids": ["R1"]}]
[{"path_nodes": ["Product:P003", "Category:C_APPLIANCE", "Rule:R2", "Window:W_R2"], "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"], "hops": 3, "rule_ids": ["R2"]}]
[{"path_nodes": ["Product:P005", "Category:C_APPAREL", "Rule:R3", "Window:W_R3"], "path_rels": ["BelongsTo", "AppliesTo", "HasWindow"], "hops": 3, "rule_ids": ["R3"]}]
```

### 3.7 `q_rule_3`，`P001` + `damage_type=null`：展开 R1 全部 4 条标准

```json
[{"path_nodes": ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1","Standard:S_R1_pkg"],   "path_rels": ["BelongsTo","AppliesTo","HasWindow","HasStandard"], "hops": 4, "rule_ids": ["R1"]},
 {"path_nodes": ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1","Standard:S_R1_stain"], "path_rels": ["BelongsTo","AppliesTo","HasWindow","HasStandard"], "hops": 4, "rule_ids": ["R1"]},
 {"path_nodes": ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1","Standard:S_R1_missing"],"path_rels": ["BelongsTo","AppliesTo","HasWindow","HasStandard"], "hops": 4, "rule_ids": ["R1"]},
 {"path_nodes": ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1","Standard:S_R1_crack"],  "path_rels": ["BelongsTo","AppliesTo","HasWindow","HasStandard"], "hops": 4, "rule_ids": ["R1"]}]
```

## 4. 空结果与异常行为（对齐契约 §5）

| 输入 | 行为 | 归属 |
| --- | --- | --- |
| 商品不存在（P999） | 0 行 / `error=E02` | E02 |
| 品类无规则（P007–P010） | 0 行 / `error=E02` | E02 |
| 规则存在但破损类型未被标准覆盖（P003 裂痕） | 3 跳 + `rule_evidence=null`、`error=null` | 非 E02，由 `decide` 转需人工 |
| 窗口外 | 3 跳（不取标准） | 非 E02；C 取 `outside_window_decision`（当前 `不可退换`） |
| 规则缺窗口（人为删边） | 0 行；`init_graph --verify-only` 同时报规则缺口 | E02 / 数据缺陷 |

## 5. 跳数口径（契约 §3.1 + D2-1 标注对齐）

| 路径 | hops | 节点数 | 触发条件 |
| --- | --- | --- | --- |
| 商品 → 品类 → 规则 → 时间窗口 | 3 | 4 | 窗口外；或破损类型未被该规则标准覆盖 |
| 商品 → 品类 → 规则 → 破损标准 | 3 | 4 | 契约保留形状，本项目不单独使用 |
| 商品 → 品类 → 规则 → 窗口 → 破损标准 | 4 | 5 | 窗口内且命中标准 |

不变量：`节点数 = hops + 1`、`len(path_rels) = hops`。第 4 跳的起点是 `Rule`（`Rule-[:HasStandard]->Standard`），`path_nodes` 记访问顺序。

## 5.1 `rule_evidence=null` 的两种情况（C 必须区分）

1. **窗口外**：`q_window` 返回 `days` 与 `outside_window_decision`，C 判 `signed_days > days` → 取结论（`不可退换`）；
2. **窗口内但标准未覆盖**：C 判 `signed_days <= days` 且 `rule_evidence=null` → `需人工`。

v1.1 §8.1 原文写"null 一律需人工"，与本条会冲突；按第 1 条优先，等 D 在 v1.2 补一句说明。

## 6. 确定性

所有查询带 `ORDER BY`；多行时按 `rule_id`（必要时加 `damage_type`）排序取首条；`retrieve()` 自测含"同一输入两次结果完全一致"用例。

## 7. 与第 1 周口径的差异（需注意）

1. **标准由 9 条减为 7 条**：R1 4 条（裂痕/缺件/包装破损/污渍）、R2 1 条（无明显破损）、R3 2 条（污渍/缺件）。标准按规则条款裁剪，不强制 5 类全覆盖。
2. **`standard_id` 的 slug**：包装破损 `package` → `pkg`（与 D2-1 的 `S_R1_pkg` 对齐）。
3. **品类改名**：`C_CLOTHING` → `C_APPAREL`。
4. **商品目录重排**：P003/P004 = 空调/洗衣机（家电），P005/P006 = 卫衣/夹克（服饰）。
5. **新增 `Rule.outside_window_decision`**：窗口外结论统一为 `不可退换`（与 D2-1 的 t_004 / t_015 标注一致），由 `q_window` 返回，C 直接取。
6. **规模**：40/35 → **38/33**（结构 28 + 订单 10；关系 23 + 订单 10）。

## 8. 实测记录（2026-12-06）

| # | 输入 | 行数 | hops | 说明 |
| --- | --- | --- | --- | --- |
| 1 | q_rule_1 P001 | 1 | [3] | R1，7 天 |
| 2 | q_rule_1 P003 | 1 | [3] | R2，15 天 |
| 3 | q_rule_1 P005 | 1 | [3] | R3，7 天 |
| 4 | q_rule_1 P007 | 0 | [] | C_DIGITAL 无规则 → E02 |
| 5 | q_rule_1 P999 | 0 | [] | 商品不存在 |
| 6 | q_rule_2 P001 + 裂痕 | 1 | [4] | S_R1_crack |
| 7 | q_rule_2 P001 + 污渍 | 1 | [4] | S_R1_stain（人为） |
| 8 | q_rule_2 P003 + 裂痕 | 0 | [] | R2 无此标准（节点层回落 3 跳） |
| 9 | q_rule_3 P001 + null | 4 | [4,4,4,4] | R1 四条标准 |
| 10 | q_rule_3 P005 + null | 2 | [4,4] | R3 两条标准 |
| 11 | retrieve(P001, 裂痕, 9) | 1 | [3] | 窗口外 |
| 12 | retrieve(P001, 裂痕) 连跑两次 | 1/1 | 一致 | 确定性 |
