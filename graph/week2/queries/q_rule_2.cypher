// =============================================================================
// q_rule_2.cypher — 破损标准判定路径（4 跳）
//
// 用途：给定商品与图片标签的破损类型，取"规则是否覆盖该破损类型"的标准节点，
//       供裁决节点判断 is_non_human（是否属非人为）与 threshold（判定阈值）。
// 参数：product_id   商品编号（必填，字符串）
//       damage_type  破损类型（选填，5 值枚举之一；传 null 则展开该规则全部标准）
//       Browser 用法 -> :param product_id => 'P001'   配合 :param damage_type => '裂痕'
// 返回：path_nodes / path_rels / hops / rule_ids  四个字段，字段名逐字固定
//       path_nodes 为 array<string>，元素格式 "Type:id"，对齐《接口契约 v1.1》§3：
//         ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1","Standard:S_R1_crack"]
// 跳数：契约 §3.1 口径——商品→品类→规则→窗口→破损标准 记 4 跳；节点数 = hops + 1 = 5
// 空结果：商品不存在、品类无规则、或该规则的破损标准不含该类型时返回 0 行（不抛异常）
// 确定性：按 rule_id + damage_type 排序
// 说明：path_nodes 是访问顺序，第 4 跳 HasStandard 的起点是 Rule 而非 Window；
//       关系类型本身真实存在，与契约 §3.1 第 3 行"窗口→破损标准 = 4 跳"一致。
//       Standard 的 standard_id 形如 S_<rule_id>_<damage_slug>，可从 id 反解 damage_type。
// =============================================================================
MATCH (p:Product {product_id: $product_id})
      -[:BelongsTo]->(c:Category)
      -[:AppliesTo]->(r:Rule)
      -[:HasWindow]->(w:Window)
MATCH (r)-[:HasStandard]->(s:Standard)
WHERE s.damage_type = coalesce($damage_type, s.damage_type)
WITH p, c, r, w, s
ORDER BY r.rule_id, s.damage_type
RETURN
  ['Product:'  + p.product_id,
   'Category:' + c.category_id,
   'Rule:'     + r.rule_id,
   'Window:'   + w.window_id,
   'Standard:' + s.standard_id] AS path_nodes,
  ['BelongsTo', 'AppliesTo', 'HasWindow', 'HasStandard'] AS path_rels,
  4 AS hops,
  [r.rule_id] AS rule_ids
