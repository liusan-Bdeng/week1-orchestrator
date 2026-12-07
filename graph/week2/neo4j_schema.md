# Neo4j 图谱 Schema 说明（第 2 周 A 侧，沿用 A-1）

对应脚本：`graph/schema.cypher`（约束与索引）、`graph/init_graph.py`（建图与灌数）。
适用版本：Neo4j 5.26 Community（Docker 镜像 `neo4j:5.26-community`）。
设计目标：让"商品—品类—规则—时间窗口/破损标准"成为一条**可查询、可比对、可复现**的路径，而不是一堆文本块。

> **角色代号说明**（对应《分工说明总览表_调整版》）：**A** 图谱与数据工程 ｜ **B** 多模态感知 ｜ **C** 编排与工具层 ｜ **D** 评测与归因 ｜ **E** 部署与可观测性 ｜ **F** 集成与交付（D、F 为同一人）；**组长** 为分工表外的统筹角色。全文以代号指代成员。

## 1. 节点属性（6 类节点，共 31 个属性；本周为 Order 增 pay_time、Rule 增 outside_window_decision）

| 节点类型 | 属性 | 类型 | 说明 |
| --- | --- | --- | --- |
| Product | product_id | string | 必填，商品主键，示例 `P001`；唯一约束 `product_id_unique` |
| Product | name | string | 必填，商品名，示例 `星海 X1 5G 手机`；检索索引 `product_name_idx` |
| Product | category_id | string | 必填，所属品类外键，示例 `C_MOBILE`；与 `Category.category_id` 一致 |
| Product | brand | string | 选填，品牌，示例 `星海` |
| Product | price | float | 必填，售价（元），示例 `3999.0`；落库时 `toFloat` |
| Product | status | string | 选填，销售状态，默认 `on_sale` |
| Category | category_id | string | 必填，品类主键，示例 `C_MOBILE`；唯一约束 `category_id_unique` |
| Category | name | string | 必填，品类名，示例 `手机数码` |
| Category | level | int | 必填，层级，示例 `1`；落库时 `toInteger` |
| Category | parent_category_id | string | 选填，父品类编号，示例 `C_DIGITAL`；仅二级品类写入，当前 5 个品类均为一层，故库中不出现该属性 |
| Rule | rule_id | string | 必填，规则主键，示例 `R1`；唯一约束 `rule_id_unique` |
| Rule | rule_name | string | 必填，规则名，示例 `手机非人为破损退换` |
| Rule | category_id | string | 必填，作用品类外键，示例 `C_MOBILE` |
| Rule | decision | string | 必填，规则结论，**只允许 3 值**：`可退换` / `不可退换` / `需人工` |
| Rule | priority | int | 必填，同品类多规则时的优先级，数字越小越优先，示例 `1` |
| Rule | outside_window_decision | string | 必填（第 2 周 D2-1 对齐新增），**窗口外结论**，只允许 3 值；当前 3 条规则均为 `不可退换`，由 `q_window.cypher` 返回、C 的 `decide` 直接取 |
| Window | window_id | string | 必填，窗口主键，由 `init_graph.py` 按 `W_<rule_id>` 生成，示例 `W_R1`（csv 不含该列，与 A-2 字段清单一致） |
| Window | days | int | 必填，窗口天数，示例 `7`；落库时 `toInteger` |
| Window | start_from | string | 必填，起算方式，示例 `签收` |
| Window | rule_id | string | 必填，所属规则外键，示例 `R1`；冗余存放便于单表核对 |
| Standard | standard_id | string | 必填，标准主键，由 `init_graph.py` 按 `S_<rule_id>_<slug>` 生成，示例 `S_R1_crack` |
| Standard | damage_type | string | 必填，破损类型，**只允许 5 值**：`裂痕` / `污渍` / `缺件` / `包装破损` / `无明显破损`；检索索引 `standard_damage_type_idx` |
| Standard | is_non_human | bool | 必填，是否属非人为，示例 `true`；落库时按字符串 `true/false` 转换 |
| Standard | threshold | string | 必填，判定阈值描述，示例 `长度≥5mm 或影响显示` |
| Standard | rule_id | string | 必填，所属规则外键，示例 `R1` |
| Order | order_id | string | 必填，订单号，示例 `O20261125001`（**注意：A-1 只要求 3 个唯一约束，故未建 order_id 唯一约束，见 §7 待确认项**） |
| Order | product_id | string | 必填，指向商品外键，示例 `P001` |
| Order | signed_date | string | 必填，签收日期，`YYYY-MM-DD`，示例 `2026-11-22` |
| Order | pay_time | string | 必填（第 2 周 A2-2 新增），支付时间，ISO 8601 含时区，示例 `2026-11-18T20:15:30+08:00`；对应 C 的 `order_info.pay_time` |
| Order | buyer_id | string | 选填，买家编号，示例 `U1001`（脱敏编号，非真实用户） |
| Order | status | string | 选填，订单状态，示例 `已签收` |

## 2. 关系（5 类，方向固定）

| 起点 | 关系类型 | 终点 | 含义 | 跳数贡献 |
| --- | --- | --- | --- | --- |
| Product | BelongsTo | Category | 商品属于品类 | 第 1 跳 |
| Category | AppliesTo | Rule | 品类适用售后规则 | 第 2 跳 |
| Rule | HasWindow | Window | 规则包含时间窗口 | 第 3 跳 |
| Rule | HasStandard | Standard | 规则包含破损标准 | 第 4 跳 |
| Order | RefersTo | Product | 订单指向商品 | 不参与规则路径，由订单查询节点单独取用 |

跳数口径（与 `eval` 的 `gold_hops`、`state.hops` 对齐）：

- `商品→品类→规则→时间窗口` 记 **3 跳**；
- 在 3 跳基础上继续取 `破损标准` 记 **4 跳**；
- 破损标准是 Rule 的第二个分支，第 4 跳的起点是 Rule 而非 Window。`path_nodes` 记录的是**访问顺序**，`path_rels` 里的关系类型本身都真实存在。
- 该口径已由《接口契约 v1.1》§3.1 确认（"商品 → 品类 → 规则 → 窗口 → 破损标准 = 4 跳"），并附不变量：`节点数 = hops + 1`、`len(path_rels) = hops`。

> 当前规模：**38 节点 / 33 关系**（结构 28 = 10 Product + 5 Category + 3 Rule + 3 Window + 7 Standard；关系 23 = 10+3+3+7，另加订单 N 笔与其 RefersTo）。
> 三个历史口径：第 1 周 33/28（9 条标准 + 3 笔订单）；第 2 周中期 40/35（9 条标准 + 10 笔订单）；按 D2-1 标注对齐后 38/33（7 条标准 + 10 笔订单）。验收以 **38/33** 为准。

## 3. 约束与索引

| 类型 | 名称 | 作用对象 | 用途 |
| --- | --- | --- | --- |
| 唯一约束 | product_id_unique | `Product.product_id` | 商品主键不重复，MERGE 幂等的前提 |
| 唯一约束 | category_id_unique | `Category.category_id` | 品类主键不重复 |
| 唯一约束 | rule_id_unique | `Rule.rule_id` | 规则主键不重复 |
| 检索索引 | product_name_idx | `Product.name` | 按商品名做实体链接 |
| 检索索引 | standard_damage_type_idx | `Standard.damage_type` | 按破损类型筛标准，支撑模态条件进入检索 |

`Window.window_id`、`Standard.standard_id`、`Order.order_id` 由脚本按固定规则生成，当前未建唯一约束（A-1 只要求 3 个），由 `check_seed.py` 的主键检查兜底。

## 4. 命名与格式约定

- 节点标签、关系类型：英文、首字母大写；关系类型用 UpperCamel（`BelongsTo`、`AppliesTo`、`HasWindow`、`HasStandard`、`RefersTo`），无中文、无空格、无下划线拼写。
- 属性名：`snake_case`，与 C-2 `state.py` 字段逐字一致（`path_nodes` / `path_rels` / `hops` / `rule_ids`）。
- 枚举：`damage_type` 与 B-2 映射表、A-2 `standards.csv`、D-3 `gold_conditions` 逐字一致，不使用"破损""裂痕破损"等异写。
- csv 全部 UTF-8 无 BOM、首行表头、无合并单元格。

## 5. 建图与自查

```bash
# 0. 连接串已在仓库根 .env（含本机演示口令，见 Q&A.md Q1/Q2），换库时改这里
# 1. 静态校验种子数据（不需要 Neo4j）
python graph/seed/check_seed.py

# 2. 一键建图（清库→建 schema→灌数→校验→出报告）
python graph/init_graph.py --reset

# 3. 只跑完整性校验
python graph/init_graph.py --verify-only

# 4. 看结构图（Browser）
CALL db.schema.visualization()
```

自查判定：`check_seed.py` 输出 `PASS` 且退出码 0；`init_graph.py` 输出孤立节点 0、规则覆盖率 3/3；`db.schema.visualization()` 返回 6 节点 5 关系。

## 6. 与《接口契约 v1.1》的字段对齐

图谱层对外只暴露契约 §3 的四个字段，类型与格式逐字一致：

| 契约字段 | 契约类型 | A 侧实际值 | 备注 |
| --- | --- | --- | --- |
| `category_id` | string | `C_MOBILE` / `C_APPLIANCE` / `C_APPAREL` / `C_DIGITAL` / `C_FRESH` | 契约示例写 `C01` 只是格式示意，本图谱用可读前缀；如 D-3 标注要求纯数字编号需统一改种子 |
| `product_id` | string | `P001`…`P010` | 与契约示例一致 |
| `path_nodes` | array\<string\> | `["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1"]` | 元素格式 `Type:id`；Standard 节点为 `S_<rule>_<slug>`，slug 可反解破损类型 |
| `path_rels` | array\<string\> | `["BelongsTo","AppliesTo","HasWindow"]` | 关系类型名，长度 = `len(path_nodes) - 1` |
| `hops` | int（只允许 3/4） | `3`（窗口外 / 标准未覆盖）/ `4`（窗口内命中标准） | 满足 `节点数 = hops + 1` |
| `rule_ids` | array\<string\> 升序 | `["R1"]` | 单行单规则 |

`error = E02` 的语义：第 2 周起由 `graph/retrieval.py` 统一映射——商品不存在 / 品类无规则 / 缺窗口时返回 **0 行**，节点写 `error=E02` + 四字段空值（`[]`、`0`）；C 也可继续用自己的 `graph_retrieve` 映射，口径一致。

## 7. 待与其他模块确认的口径

| 序号 | 待确认点 | 我的取值 | 需要谁确认 |
| --- | --- | --- | --- |
| 1 | ~~第 4 跳口径~~ **已关闭**：接口契约 v1.1 §3.1 明确"商品→品类→规则→窗口→破损标准 = 4 跳" | `path_nodes` 按访问顺序记录（Rule→Window→Standard），`path_rels` 保留真实关系类型 | 已由D在 v1.0 定稿 |
| 2 | `hops` 为 3 或 4，不出现其他值；无规则时返回 0 行而非报错 | 无规则 → 0 行（对应错误码 E02） | D |
| 3 | `Order.order_id` 是否需要唯一约束（当前按 A-1 只建 3 个唯一约束） | 未建，靠脚本与 csv 校验兜底 | 组长 / E（E-4 灌数） |
| 4 | `Category.parent_category_id` 当前为空，是否需要强制写入 | 仅二级品类写入 | C（意图路由是否按层级匹配品类） |
| 5 | ~~契约四字段没有 `is_non_human` / `threshold`~~ **v1.1 已关闭**：新增 `rule_evidence`（`standard_id / damage_type / is_non_human / threshold`），由 `graph/retrieval.py` 回填；不进路径、不影响 hops | 已按 v1.1 §8.1 实现，见 `graph/queries/q_evidence.cypher` | D 已定稿 |
| 6 | `path_rels` 元素格式契约未规定 | 用关系类型名 `BelongsTo`，非 `Product-[:BelongsTo]->Category` 整串 | C（透传时是否需整串） |
| 7 | 窗口外结论 | `Rule.outside_window_decision = 不可退换`（3 条规则），与 t_004 / t_015 标注一致 | 已定稿（D2-2），无待确认 |
| 8 | 标准条数 | 7 条，按规则条款裁剪（R2 仅 1 条） | D（标注不要假设每条规则 5 类全覆盖） |
