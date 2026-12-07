# A2-6 标注路径核验清单（20 条全列）

> 生成：2026-12-06 12:47:44　|　脚本：`eval/path_check.py`　|　数据源：`eval/input/tasks.json`（sha256 `4c0f5ebae9e47f71…`，只读，未修改）
> 实跑环境：Neo4j 5.26 community + 本项目 seed（10 Product / 5 Category / 3 Rule / 3 Window / 9 Standard / 10 Order）
> 结论口径：标注结构 → 逐边 MATCH → `retrieval.retrieve()` 实跑，三者全一致才算“通过”。

## 1. 汇总

| 项 | 值 |
| --- | --- |
| 任务总数 | 20 |
| 通过 | **20** |
| 不通过 | **0** |
| gold_answer 分布 | {"可退换": 5, "不可退换": 6, "需人工": 9} |
| gold_hops 分布 | {"4": 8, "3": 8, "0": 4} |
| 实测 hops 分布 | {"4": 8, "3": 8, "0": 4} |

### 不通过原因分组

| 分组 | 条数 |
| --- | --- |
| - | 0 |

## 2. 逐条结论

| # | task_id | 结论 | gold_answer | gold_hops | 实测 hops | 首个断点 / 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | t_001 | **通过** | 可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 2 | t_002 | **通过** | 可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 3 | t_003 | **通过** | 可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 4 | t_004 | **通过** | 不可退换 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 5 | t_005 | **通过** | 不可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 6 | t_006 | **通过** | 可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 7 | t_007 | **通过** | 可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 8 | t_008 | **通过** | 需人工 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 9 | t_009 | **通过** | 需人工 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 10 | t_010 | **通过** | 需人工 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 11 | t_011 | **通过** | 需人工 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 12 | t_012 | **通过** | 需人工 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 13 | t_013 | **通过** | 不可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 14 | t_014 | **通过** | 不可退换 | 4 | 4 | 路径、hops、rule_ids 与实跑一致 |
| 15 | t_015 | **通过** | 不可退换 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 16 | t_016 | **通过** | 不可退换 | 3 | 3 | 路径、hops、rule_ids 与实跑一致 |
| 17 | t_017 | **通过** | 需人工 | 0 | 0 | gold_path 为空，按 C_DIGITAL 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口 |
| 18 | t_018 | **通过** | 需人工 | 0 | 0 | gold_path 为空，按 C_DIGITAL 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口 |
| 19 | t_019 | **通过** | 需人工 | 0 | 0 | gold_path 为空，按 C_FRESH 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口 |
| 20 | t_020 | **通过** | 需人工 | 0 | 0 | gold_path 为空，按 C_FRESH 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口 |

## 3. 逐条证据（gold_path vs 实跑 path_nodes）

### t_001　通过
- query：屏幕有明显裂痕，用了三天就坏了，能退换吗？（订单号 O20261129001）
- query 解析签收天数：未写明（按窗口内处理）
- gold（hops=4）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 实测（hops=4，error=None）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 说明：路径、hops、rule_ids 与实跑一致

### t_002　通过
- query：开箱发现配件缺件，包装里少了充电头，能退换吗？（订单号 O20261130002）
- query 解析签收天数：未写明（按窗口内处理）
- gold（hops=4）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_missing`
- 实测（hops=4，error=None）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_missing`
- 说明：路径、hops、rule_ids 与实跑一致

### t_003　通过
- query：外包装被压破了，机器还没拆，签收第 7 天，能退换吗？（订单号 O20261128003）
- query 解析签收天数：7
- gold（hops=4）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_pkg`
- 实测（hops=4，error=None）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_pkg`
- 说明：路径、hops、rule_ids 与实跑一致

### t_004　通过
- query：手机屏幕有裂痕，签收已经 9 天了，还能退换吗？（订单号 O20261125004）
- query 解析签收天数：9
- gold（hops=3）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1`
- 实测（hops=3，error=None）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1`
- 说明：路径、hops、rule_ids 与实跑一致

### t_005　通过
- query：机身有液体进过的污渍，可能是自己洒了饮料，能退换吗？（订单号 O20261130005）
- query 解析签收天数：未写明（按窗口内处理）
- gold（hops=4）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_stain`
- 实测（hops=4，error=None）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_stain`
- 说明：路径、hops、rule_ids 与实跑一致

### t_006　通过
- query：后盖裂痕，签收正好第 7 天，能退换吗？（订单号 O20261128006）
- query 解析签收天数：7
- gold（hops=4）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 实测（hops=4，error=None）：`Product:P002 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 说明：路径、hops、rule_ids 与实跑一致

### t_007　通过
- query：刚收到两天屏幕就有裂痕，不是我摔的，能退换吗？（订单号 O20261203007）
- query 解析签收天数：未写明（按窗口内处理）
- gold（hops=4）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 实测（hops=4，error=None）：`Product:P001 → Category:C_MOBILE → Rule:R1 → Window:W_R1 → Standard:S_R1_crack`
- 说明：路径、hops、rule_ids 与实跑一致

### t_008　通过
- query：空调外壳有裂痕，签收 10 天，能退换吗？（订单号 O20261124008）
- query 解析签收天数：10
- gold（hops=3）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 实测（hops=3，error=None）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 说明：路径、hops、rule_ids 与实跑一致

### t_009　通过
- query：洗衣机包装箱破损，机器还没安装，签收 14 天，能退换吗？（订单号 O20261120009）
- query 解析签收天数：14
- gold（hops=3）：`Product:P004 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 实测（hops=3，error=None）：`Product:P004 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 说明：路径、hops、rule_ids 与实跑一致

### t_010　通过
- query：安装时发现少了排水管，签收第 15 天，能退换吗？（订单号 O20261120010）
- query 解析签收天数：15
- gold（hops=3）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 实测（hops=3，error=None）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 说明：路径、hops、rule_ids 与实跑一致

### t_011　通过
- query：内筒有明显污渍，签收 8 天，能退换吗？（订单号 O20261126011）
- query 解析签收天数：8
- gold（hops=3）：`Product:P004 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 实测（hops=3，error=None）：`Product:P004 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 说明：路径、hops、rule_ids 与实跑一致

### t_012　通过
- query：室内机面板裂了，签收 12 天，怎么处理？（订单号 O20261122012）
- query 解析签收天数：12
- gold（hops=3）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 实测（hops=3，error=None）：`Product:P003 → Category:C_APPLIANCE → Rule:R2 → Window:W_R2`
- 说明：路径、hops、rule_ids 与实跑一致

### t_013　通过
- query：卫衣上有大片油渍，洗不掉，签收 3 天，能退换吗？（订单号 O20261201013）
- query 解析签收天数：3
- gold（hops=4）：`Product:P005 → Category:C_APPAREL → Rule:R3 → Window:W_R3 → Standard:S_R3_stain`
- 实测（hops=4，error=None）：`Product:P005 → Category:C_APPAREL → Rule:R3 → Window:W_R3 → Standard:S_R3_stain`
- 说明：路径、hops、rule_ids 与实跑一致

### t_014　通过
- query：夹克少了拉链头，签收 5 天，能退换吗？（订单号 O20261130014）
- query 解析签收天数：5
- gold（hops=4）：`Product:P006 → Category:C_APPAREL → Rule:R3 → Window:W_R3 → Standard:S_R3_missing`
- 实测（hops=4，error=None）：`Product:P006 → Category:C_APPAREL → Rule:R3 → Window:W_R3 → Standard:S_R3_missing`
- 说明：路径、hops、rule_ids 与实跑一致

### t_015　通过
- query：卫衣下摆撕裂，签收 8 天，能退换吗？（订单号 O20261126015）
- query 解析签收天数：8
- gold（hops=3）：`Product:P005 → Category:C_APPAREL → Rule:R3 → Window:W_R3`
- 实测（hops=3，error=None）：`Product:P005 → Category:C_APPAREL → Rule:R3 → Window:W_R3`
- 说明：路径、hops、rule_ids 与实跑一致

### t_016　通过
- query：夹克不喜欢颜色了，签收 2 天，能退换吗？（订单号 O20261202016）
- query 解析签收天数：2
- gold（hops=3）：`Product:P006 → Category:C_APPAREL → Rule:R3 → Window:W_R3`
- 实测（hops=3，error=None）：`Product:P006 → Category:C_APPAREL → Rule:R3 → Window:W_R3`
- 说明：路径、hops、rule_ids 与实跑一致

### t_017　通过
- query：耳机充电仓有裂痕，签收 30 天，能退换吗？（订单号 O20261201017）
- query 解析签收天数：30
- gold（hops=0）：`[]`
- 实测（hops=0，error=E02）：`[]`
- 说明：gold_path 为空，按 C_DIGITAL 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口

### t_018　通过
- query：键盘外包装破损，签收 6 天，能退换吗？（订单号 O20261128018）
- query 解析签收天数：6
- gold（hops=0）：`[]`
- 实测（hops=0，error=E02）：`[]`
- 说明：gold_path 为空，按 C_DIGITAL 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口

### t_019　通过
- query：米袋外包装有污渍，签收 1 天，能退换吗？（订单号 O20261130019）
- query 解析签收天数：1
- gold（hops=0）：`[]`
- 实测（hops=0，error=E02）：`[]`
- 说明：gold_path 为空，按 C_FRESH 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口

### t_020　通过
- query：车厘子盒子压破了，果品有破损，签收 2 天，能退换吗？（订单号 O20261129020）
- query 解析签收天数：2
- gold（hops=0）：`[]`
- 实测（hops=0，error=E02）：`[]`
- 说明：gold_path 为空，按 C_FRESH 品类级复核：2 个商品均返回空路径 + E02；tasks.json 未给 product_id，属标注字段缺口

## 4. 口径说明（2026-12-06 已按 D2-1 标注对齐）

A2-6 首轮核验时是 9/20，原因是标注与第 1 周 seed 是两套目录。按组长要求"以标注为准"对齐 seed 后已 **20/20 通过**，
下面记录对齐内容，供 D2-2 定稿时核对（A 未修改 `eval/input/tasks.json`）：

| 项 | 对齐前（seed） | 对齐后（= 标注） |
| --- | --- | --- |
| 品类 | `C_CLOTHING` | `C_APPAREL` |
| P003/P004 | 笔记本 / 平板（`C_DIGITAL`） | 空调 / 洗衣机（`C_APPLIANCE`） |
| P005/P006 | 空气炸锅 / 电饭煲（`C_APPLIANCE`） | 卫衣 / 夹克（`C_APPAREL`） |
| 包装破损 slug | `S_R1_package` | `S_R1_pkg` |
| 标准条数 | 9（R1 4 / R2 3 / R3 2） | 7（R1 4 / R2 1 / R3 2） |
| 规模 | 40 节点 / 35 关系 | 38 节点 / 33 关系 |

仍需 D 侧定的两件事：

| 问题 | 影响 | 建议 |
| --- | --- | --- |
| E02 样本 `gold_path=[]` 且无 `product_id` | t_017～t_020 | `gold_conditions` 增可选 `product_id`，否则只能做品类级复核 |
| 窗口外结论 | 已定稿 | `Rule.outside_window_decision = 不可退换`，与 t_004/t_015 标注一致，无需改标注 |

## 5. 复跑方式

```bash
cd ~/test/zmt/work/work2/pi
python eval/path_check.py            # 生成 md/csv/json
python eval/path_check.py --help
```

> 本清单不修改 `eval/input/tasks.json`；如需定稿，请组长改标注后重跑本脚本，A 再按新结果复检。
