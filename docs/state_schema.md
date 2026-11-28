# C-2 State 契约 v1.0

以下逐行引用冻结接口 §3（不改字段、类型、默认值、写入方）。

| 字段名 | 类型 | 必填 | 默认值 | 写入方 | 说明 |
|---|---|---|---|---|---|
| `task_id` | string | 是 | 无 | C | 一次调用的唯一标识，评测集里唯一 |
| `query` | string | 是 | 无 | C | 用户原始诉求文本，**不改写、不截断** |
| `image_path` | string \| null | 否 | null | C | 图片绝对或相对路径 |
| `image_result` | object \| null | 否 | null | B | 见 §4.6，7 字段结构 |
| `intent` | string | 是 | 无 | C | 意图标签，枚举见 §8 待确认项 |
| `category_id` | string \| null | 否 | null | A | 品类 ID，如 `C01` |
| `product_id` | string \| null | 否 | null | A | 商品 ID，如 `P001` |
| `path_nodes` | array\<string\> | 否 | `[]` | A | 路径节点序列，如 `["Product:P001","Category:C01","Rule:R01","Window:W01"]` |
| `path_rels` | array\<string\> | 否 | `[]` | A | 路径关系序列，长度比 `path_nodes` 少 1 |
| `hops` | int | 否 | 0 | A | 跳数，**只允许 3 或 4**；口径见 §3.1 |
| `rule_ids` | array\<string\> | 否 | `[]` | A | 命中的规则 ID，按 `rule_id` 升序 |
| `order_info` | object \| null | 否 | null | C | 订单事实，结构见 §8 待确认项 |
| `decision` | string \| null | 否 | null | C | `可退换` / `不可退换` / `需人工` |
| `reason` | string \| null | 否 | null | C | 裁决理由，需含命中的 rule_id 与窗口天数 |
| `error` | string \| null | 否 | null | 任意 | 错误码 `E01`~`E04`，正常时为 null |


## 实现口径
- `AgentState` 定义严格 15 字段；`task_id/query/intent` 标记 Required。`TaskInput` 只校验入口必需的 task_id/query 和可空 image_path。intent 由路由产生；入口不虚构默认值，视觉异常后路由记录“其他”以形成完整终态。此阶段划分需 D/F 确认。
- hops=0 仅为空结果；成功检索为 3 或 4；破损退换自动裁决要求完整窗口/标准证据。
- 轨迹、run_id、规则详细属性、检索实际参数保存在独立运行结果或日志，不进入 State。
- 公开节点返回合并后的 state；内部 LangGraph 节点返回字段增量。
- intent 三值与 order_info 内部结构仍是 §8 待确认项；当前 Mock 使用 order_id/product_id/category_id/signed_days。

## A 接入补充（不改变上表）
实际 A ID 如 P001/C_MOBILE/R1，路径关系为 BelongsTo/AppliesTo/HasWindow/HasStandard。A 模式 order_info 原样保留 order_id/product_id/signed_date/buyer_id/status，另派生 category_id/signed_days/as_of_date（待 D/F 确认）。图谱文字 threshold 与规则证据只留在独立 trace，不新增 rule_evidence。详见 a_integration.md。
