// =============================================================================
// q_rule_3.cypher — 完整证据链（窗口 + 全部破损标准，3/4 跳自适应）
//
// 用途：一次取回某商品的窗口与全部破损标准，用于裁决节点比对，也用于评测比对
//       "标准推理路径是否走全"——这是"多跳断裂"归因的取证查询：
//       窗口缺失时本查询返回 0 行，标准未覆盖时返回 hops=3 的行。
// 参数：product_id   商品编号（必填，字符串）
//       damage_type  破损类型（选填，传 null 则展开全部标准）
//       Browser 用法 -> :param product_id => 'P007'
// 返回：path_nodes / path_rels / hops / rule_ids  四个字段，字段名逐字固定
//       path_nodes 为 array<string>，元素格式 "Type:id"（接口契约 v1.1 §3）
// 跳数：含破损标准 4 跳（5 节点），未命中标准时退回 3 跳窗口路径（4 节点）
// 空结果：商品不存在、品类无规则、或规则缺窗口时返回 0 行（不抛异常）
// 确定性：按 rule_id + damage_type 排序，同一输入两次结果一致
// =============================================================================
MATCH (p:Product {product_id: $product_id})
      -[:BelongsTo]->(c:Category)
      -[:AppliesTo]->(r:Rule)
      -[:HasWindow]->(w:Window)
OPTIONAL MATCH (r)-[:HasStandard]->(s:Standard)
WHERE s IS NULL OR s.damage_type = coalesce($damage_type, s.damage_type)
WITH p, c, r, w, s
ORDER BY r.rule_id, s.damage_type
RETURN
  CASE
    WHEN s IS NULL THEN
      ['Product:'  + p.product_id,
       'Category:' + c.category_id,
       'Rule:'     + r.rule_id,
       'Window:'   + w.window_id]
    ELSE
      ['Product:'  + p.product_id,
       'Category:' + c.category_id,
       'Rule:'     + r.rule_id,
       'Window:'   + w.window_id,
       'Standard:' + s.standard_id]
  END AS path_nodes,
  CASE
    WHEN s IS NULL THEN ['BelongsTo', 'AppliesTo', 'HasWindow']
    ELSE ['BelongsTo', 'AppliesTo', 'HasWindow', 'HasStandard']
  END AS path_rels,
  CASE WHEN s IS NULL THEN 3 ELSE 4 END AS hops,
  [r.rule_id] AS rule_ids
