# 图谱初始化与完整性报告（第 2 周 A2-3）

> **历史记录说明**：本文件生成于 2026-12-06 03:09（容器内执行），当时口径是"9 条标准 + 10 笔订单 = 40 节点 / 35 关系"。
> 第 2 周按 D2-1 标注对齐后标准改为 7 条，当前口径是 **38 节点 / 33 关系**，以 `docs/graph_report.md` 为准；
> 本文件仅作为"compose 能自动灌数"的执行证据保留。
> 另注：本文件原为容器内 root 生成（宿主上属 root:root，无法直接编辑），已重建为当前用户所有。

> 本文件由 `graph/init_graph.py --report` 生成，数字取自本次真实执行，请勿手改；重跑脚本会刷新。
> 生成时间：2026-12-06 03:09:00　|　耗时：2.4 s　|　Neo4j：5.26.34 community

## 1. 执行环境

| 项 | 值 |
| --- | --- |
| 连接地址 | `bolt://neo4j:7687` |
| 数据库 | `neo4j` |
| 账号 | `neo4j`（口令来自 .env / 环境变量，代码、日志、报告均不出现） |
| 本次执行模式 | reset（清库重建） |
| 建图命令 | 本机 `python graph/init_graph.py --reset`；容器 `python deploy/init_data.py --wait 180 --reset` |
| 参考日（算签收天数） | 2026-11-28（与 C 的 smoke 用例一致） |
| 种子行数 | categories.csv 5 行, products.csv 10 行, rules.csv 3 行, windows.csv 3 行, standards.csv 9 行, orders.csv 10 行 |

## 2. 节点与关系计数

| 节点标签 | 数量 |
| --- | --- |
| Order | 10 |
| Standard | 9 |
| Window | 3 |
| Rule | 3 |
| Category | 5 |
| Product | 10 |
| **合计** | **40** |

| 关系类型 | 数量 |
| --- | --- |
| BelongsTo | 10 |
| AppliesTo | 3 |
| HasWindow | 3 |
| HasStandard | 9 |
| RefersTo | 10 |
| **合计** | **35** |

- 计数口径：30 个结构节点（10 Product + 5 Category + 3 Rule + 3 Window + 9 Standard）+ 订单数 N；关系 25 条 + 订单数 N。
- 本次 N = 10，预期 40 节点 / 35 关系，实测 40 / 35，**一致**。
- 与第 1 周“33 节点 / 28 关系”的差异：第 1 周 orders.csv 为 3 笔（30+3=33）；本周 A2-2 补到 10 笔（30+10=40）。**不是数据丢失，是订单数变化**，详见 `docs/selfcheck_yanghaobo.md` 的“清单数字冲突”一节。
- 唯一约束：3/3（category_id_unique, product_id_unique, rule_id_unique）
- 检索索引：2/2（product_name_idx, standard_damage_type_idx）

## 3. 完整性校验

| 校验项 | 结果 | 判定 |
| --- | --- | --- |
| 孤立节点数 | 0 | PASS（必须为 0） |
| 3 条规则覆盖率 | 3/3 | PASS |
| 订单数 | 10 | PASS（A2-2 要求 10 笔） |
| 订单 → 商品外键 | 0 笔悬空 | PASS（0 悬空） |
| 订单 pay_time 含时区 | 0 笔缺失 | PASS（0 缺失） |
| 悬空关系 | 由 MERGE 前 MATCH 保证，缺失即报错退出 | PASS |

## 4. 各商品命中窗口数

| 商品编号 | 商品名 | 命中窗口数 | 命中规则 |
| --- | --- | --- | --- |
| P001 | 星海 X1 5G 手机 | 1 | R1 |
| P002 | 星海 X1 Pro 手机 | 1 | R1 |
| P003 | 云舟 14 轻薄本 | 0 | 无规则（E02 场景） |
| P004 | 云舟 Air 平板 | 0 | 无规则（E02 场景） |
| P005 | 沁风 5L 空气炸锅 | 1 | R2 |
| P006 | 沁风 4L 电饭煲 | 1 | R2 |
| P007 | 轻岚 三合一冲锋衣 | 1 | R3 |
| P008 | 轻岚 轻量跑鞋 | 1 | R3 |
| P009 | 鲜屿 车厘子礼盒 | 0 | 无规则（E02 场景） |
| P010 | 鲜屿 大闸蟹礼券 | 0 | 无规则（E02 场景） |

（C_DIGITAL、C_FRESH 两个品类暂无规则，P003、P004、P009、P010 命中窗口 0，正是接口错误码 E02「无匹配规则」的复现样本；这是已知口径，不算缺陷。）

## 5. 订单窗口覆盖（A2-2，参考日 2026-11-28）

| 订单 | 商品 | 签收日 | 签收天数 | 命中规则 | 窗口天数 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| O20261125001 | P001 | 2026-11-22 | 6 | R1 | 7 | 窗口内 |
| O20261125002 | P005 | 2026-11-15 | 13 | R2 | 15 | 窗口内 |
| O20261125003 | P007 | 2026-11-25 | 3 | R3 | 7 | 窗口内 |
| O20261128004 | P002 | 2026-11-21 | 7 | R1 | 7 | 窗口内 |
| O20261128005 | P001 | 2026-11-19 | 9 | R1 | 7 | 窗口外 |
| O20261128006 | P006 | 2026-11-21 | 7 | R2 | 15 | 窗口内 |
| O20261128007 | P005 | 2026-11-13 | 15 | R2 | 15 | 窗口内 |
| O20261128008 | P006 | 2026-11-08 | 20 | R2 | 15 | 窗口外 |
| O20261128009 | P008 | 2026-11-24 | 4 | R3 | 7 | 窗口内 |
| O20261128010 | P007 | 2026-11-20 | 8 | R3 | 7 | 窗口外 |

- 覆盖要求：R1 手机 7 天内/外、R2 家电 15 天内/外、R3 服饰 7 天内/外；本次三类均有窗口内与窗口外（含 7 天、15 天边界）样本。
- 窗口外样本：O20261128005、O20261128008、O20261128010。
- pay_time 为 ISO 8601 含 `+08:00`，直接对应 C 的 `order_info.pay_time`；`signed_days` 由参考日与 `signed_date` 计算，与 C 的 smoke 用例（2026-11-28）一致。

## 6. 三条规则路径抽样（q_rule_1 实跑）

`path_nodes` 为 `array<string>`，元素格式 `Type:id`（接口契约 v1.1 §3）；下表“窗口”列为路径末节点。

| 商品 | hops | rule_ids | 窗口节点 | 路径 |
| --- | --- | --- | --- | --- |
| P001 | 3 | R1 | `Window:W_R1` | `Product:P001 -[:BelongsTo]-> Category:C_MOBILE -[:AppliesTo]-> Rule:R1 -[:HasWindow]-> Window:W_R1` |
| P005 | 3 | R2 | `Window:W_R2` | `Product:P005 -[:BelongsTo]-> Category:C_APPLIANCE -[:AppliesTo]-> Rule:R2 -[:HasWindow]-> Window:W_R2` |
| P007 | 3 | R3 | `Window:W_R3` | `Product:P007 -[:BelongsTo]-> Category:C_CLOTHING -[:AppliesTo]-> Rule:R3 -[:HasWindow]-> Window:W_R3` |

## 7. 截图（验收要求 3 张，已就位 3/3）

| 序号 | 截图内容 | 文件 | 状态 |
| --- | --- | --- | --- |
| 1 | `CALL db.schema.visualization()` 的 6 节点 5 关系图 | `docs/screenshots/graph_visualization_20261206.png` | 已完成 |
| 2 | 节点/关系计数查询结果（与第 2 节数字一致） | `docs/screenshots/graph_counts_20261206.png` | 已完成 |
| 3 | 本脚本日志（终端或 `graph/logs/init_*.log`） | `docs/screenshots/graph_init_log_20261206.png` | 已完成 |

补图要求：截图需含窗口标题或系统时间，能看出是本机真实运行；不使用聊天记录截图。
