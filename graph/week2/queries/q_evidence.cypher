// =============================================================================
// q_evidence.cypher — 规则证据（rule_evidence）单条查询（v1.1 §8.1 辅助查询）
//
// 用途：四字段路径不含 Standard 的属性；本查询按 rule_id + damage_type 取
//       is_non_human / threshold，由 graph/retrieval.py 回填 rule_evidence。
// 参数：rule_id（必填）、damage_type（必填，5 值枚举之一）
// 返回：standard_id / damage_type / is_non_human / threshold（4 子字段）
// 说明：不参与 hops 计算，不进入 path_nodes / path_rels；查不到返回 0 行。
// =============================================================================
MATCH (r:Rule {rule_id: $rule_id})-[:HasStandard]->(s:Standard)
WHERE s.damage_type = $damage_type
RETURN s.standard_id AS standard_id,
       s.damage_type AS damage_type,
       s.is_non_human AS is_non_human,
       s.threshold AS threshold
ORDER BY s.standard_id
LIMIT 1
