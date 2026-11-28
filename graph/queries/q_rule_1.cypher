// =============================================================================
// q_rule_1.cypher — 时间窗口判定路径（3 跳）
//
// 用途：给定商品，沿 商品→品类→规则→时间窗口 取到该商品适用的售后窗口，
//       供裁决节点比对"签收天数是否在窗口内"。
// 参数：product_id  商品编号（必填，字符串）
//       Neo4j Browser 用法 ->  :param product_id => 'P001'
// 返回：path_nodes / path_rels / hops / rule_ids  四个字段，字段名逐字固定
//       path_nodes 为 array<string>，元素格式 "Type:id"，对齐《接口契约 v1.0》§3：
//         ["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1"]
//       path_rels 为 array<string>（关系类型名），长度 = len(path_nodes) - 1
// 跳数：商品→品类(1)→规则(2)→窗口(3)，故 hops 恒为 3；节点数 = hops + 1 = 4
// 空结果：product_id 不存在或该品类无规则时返回 0 行（不抛异常），由 C 映射为 E02
// 确定性：按 rule_id 排序，同一输入两次结果完全一致
// =============================================================================
MATCH path = (p:Product {product_id: $product_id})
             -[:BelongsTo]->(c:Category)
             -[:AppliesTo]->(r:Rule)
             -[:HasWindow]->(w:Window)
WITH path, p, c, r, w
ORDER BY r.rule_id
RETURN
  ['Product:'  + p.product_id,
   'Category:' + c.category_id,
   'Rule:'     + r.rule_id,
   'Window:'   + w.window_id] AS path_nodes,
  [rel IN relationships(path) | type(rel)] AS path_rels,
  length(path) AS hops,
  [r.rule_id] AS rule_ids
