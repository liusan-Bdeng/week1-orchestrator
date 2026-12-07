// =============================================================================
// q_window.cypher — 取规则窗口天数（辅助查询，用于 signed_days 与窗口比较）
//
// 用途：A2-1 节点入参含 signed_days；窗口外只需返回 3 跳窗口路径，
//       不必再取 Standard。窗口天数不进入四字段，只用于选择路径深度。
// 参数：rule_id（必填）
// 返回：window_id / days / start_from / outside_window_decision；查不到返回 0 行。
//       outside_window_decision 为规则的“窗口外结论”（第 2 周按 D2-1 口径统一为“不可退换”），
//       C 的 decide 在 signed_days > days 时直接取该值，不要在代码里硬编码。
// =============================================================================
MATCH (r:Rule {rule_id: $rule_id})-[:HasWindow]->(w:Window)
RETURN w.window_id AS window_id,
       w.days AS days,
       w.start_from AS start_from,
       r.outside_window_decision AS outside_window_decision
ORDER BY w.window_id
LIMIT 1
