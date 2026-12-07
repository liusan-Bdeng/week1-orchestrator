// =============================================================================
// schema.cypher — 多模态电商售后 GraphRAG 智能体 · 图谱结构与约束（第 1 周 A-1）
//
// 目标：空库执行零报错；执行后可承载 6 类节点 / 5 类关系。
// 用法：Neo4j Browser 整段粘贴执行，或由 init_graph.py 逐句执行（幂等）。
//
// 命名约定：
//   节点标签、关系类型、属性名全部为英文，首字母大写（关系类型用 UpperCamel）；
//   属性名 snake_case；禁用中文名、拼音缩写与空格。
// 跳数口径（与评测集 gold_hops 对齐）：
//   商品→品类→规则→时间窗口        记 3 跳
//   在 3 跳基础上继续取破损标准      记 4 跳
// =============================================================================

// -----------------------------------------------------------------------------
// 1. 唯一约束（3 条）：保障实体主键不重复，MERGE 灌数的幂等前提
// -----------------------------------------------------------------------------
CREATE CONSTRAINT product_id_unique IF NOT EXISTS
FOR (p:Product) REQUIRE p.product_id IS UNIQUE;

CREATE CONSTRAINT category_id_unique IF NOT EXISTS
FOR (c:Category) REQUIRE c.category_id IS UNIQUE;

CREATE CONSTRAINT rule_id_unique IF NOT EXISTS
FOR (r:Rule) REQUIRE r.rule_id IS UNIQUE;

// -----------------------------------------------------------------------------
// 2. 检索索引（2 条）：覆盖商详页按名称找商品、按破损类型筛标准两个高频入口
// -----------------------------------------------------------------------------
CREATE INDEX product_name_idx IF NOT EXISTS
FOR (p:Product) ON (p.name);

CREATE INDEX standard_damage_type_idx IF NOT EXISTS
FOR (s:Standard) ON (s.damage_type);

// -----------------------------------------------------------------------------
// 3. 6 类节点与 5 类关系的结构说明（Cypher 无法声明"必填"，此处仅作约束口径）
//
//   (:Product   {product_id, name, category_id, brand, price, status})
//   (:Category  {category_id, name, level, parent_category_id})
//   (:Rule      {rule_id, rule_name, category_id, decision, priority})
//   (:Window    {window_id, days, start_from, rule_id})
//   (:Standard  {standard_id, damage_type, is_non_human, threshold, rule_id})
//   (:Order     {order_id, product_id, signed_date, buyer_id, status})
//
//   属性总数 6+4+5+4+5+5 = 29，与 graph/neo4j_schema.md 表格逐条对应。
//   Category.parent_category_id 仅在二级品类时写入，当前 5 个品类均为一层，故库中不出现该属性（赋 null 即删除）。
//
//   (:Product)-[:BelongsTo]->(:Category)    商品属于品类
//   (:Category)-[:AppliesTo]->(:Rule)       品类适用售后规则
//   (:Rule)-[:HasWindow]->(:Window)         规则包含时间窗口
//   (:Rule)-[:HasStandard]->(:Standard)     规则包含破损标准
//   (:Order)-[:RefersTo]->(:Product)        订单指向商品
// -----------------------------------------------------------------------------
