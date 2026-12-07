# W2 C State 契约（v1.1，16 字段）

唯一依据：[接口契约 v1.1](interface_v1.md) §3。

| 字段名 | 类型 | 必填 | 默认值 | 写入方 | 说明 |
|---|---|---|---|---|---|
| `task_id` | string | 是 | 无 | C | 一次调用的唯一标识，评测集里唯一 |
| `query` | string | 是 | 无 | C | 用户原始诉求文本，**不改写、不截断** |
| `image_path` | string \| null | 否 | null | C | 图片绝对或相对路径 |
| `image_result` | object \| null | 否 | null | B | 见 §4.6，7 字段结构 |
| `intent` | string | 是 | 无 | C | 意图标签，三值枚举见 §8.3 |
| `category_id` | string \| null | 否 | null | A | 品类 ID，如 `C_MOBILE` |
| `product_id` | string \| null | 否 | null | A | 商品 ID，如 `P001` |
| `path_nodes` | array\<string\> | 否 | `[]` | A | 路径节点序列，如 `["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1"]` |
| `path_rels` | array\<string\> | 否 | `[]` | A | 路径关系序列，长度比 `path_nodes` 少 1 |
| `hops` | int | 否 | 0 | A | 跳数，**正常为 3 或 4，无规则为 0**；口径见 §3.1 |
| `rule_ids` | array\<string\> | 否 | `[]` | A | 命中的规则 ID，按 `rule_id` 升序 |
| `rule_evidence` | object \| null | 否 | null | A | **v1.1 新增**。规则证据（是否非人为、判定阈值），结构见 §8.1；为 null 时 `decide` 一律转 `需人工` |
| `order_info` | object \| null | 否 | null | C | 订单事实，5 字段结构见 §8.2 |
| `decision` | string \| null | 否 | null | C | `可退换` / `不可退换` / `需人工` |
| `reason` | string \| null | 否 | null | C | 裁决理由，需含命中的 rule_id 与窗口天数 |
| `error` | string \| null | 否 | null | 任意 | 错误码 `E01`~`E04`，正常时为 null |

## 实现与验收

- `initial_state` 初始化 15 个字段（含 `rule_evidence=None`）；必填 `intent` 由路由节点产生，五节点结束后恰好 16 个字段。原 15 字段名、类型及默认值不变。
- `rule_evidence` 仅由图谱检索节点写入，四个子字段 `standard_id` / `damage_type` / `is_non_human` / `threshold`，类型为 string / string / bool / string；原文阈值不改写。查无标准或旧四字段直传缺省时为 null，正式严格模式 `decide` 一律转人工；窗口外优先建议只用于显式诊断（待会签）。证据不参与路径长度计算。
- `intent` 三值：售后退换、售后咨询、其他。原始 query 不改写。
- `order_info` 恰好五键：order_id / product_id / pay_time / signed_days / status；pay_time 是含时区 ISO 8601，signed_days 是非负整数；缺失或无效整笔为 null + E03。
- `image_result` 保留 B 的七个核心字段，外部 recognize 的 error 提升到 State.error；model 按 §8.4 格式校验。
- 3/4 跳按实际返回；0 仅空结果。路径不添加 rule_evidence；规则 ID 升序。
- 公开节点入参出参完整 state，内部节点仅返回自身负责增量；轨迹、run_id、工具 I/O 不属于 State。
- 异常五行轨迹，首个 error 保留，decide=需人工；无证据本身不等于无规则，可保留 error=null。

## 1.3 补充
实际 A retrieve() 的七键返回由 C adapter 映射；error 写入 State，四字段与证据原样传递。signed_days 预读来自真实订单快照，节点顺序不变。Trace 版本 week2-c-v1.1-r3。详见 integration_log.md。
