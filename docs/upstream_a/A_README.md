# 多模态电商售后 GraphRAG 智能体 · 图谱与数据工程（角色 A）

> 仓库状态：**第 1 周（w1）+ 第 2 周（w2）A 侧交付已完成并合并**；B/C/E/D 的代码按周并入对应目录。
> 维护人：A（图谱与数据工程）　|　接口基准：《接口契约 v1.1》　|　最近更新：2026-12-06
> 交接提示：新接手的人从第 1、4、9 节开始读，遇到环境问题直接翻 `Q&A.md`；要跟其他成员对齐的口径在 `confirm_list.md`。

> **角色代号说明**（对应《分工说明总览表_调整版》）：**A** 图谱与数据工程 ｜ **B** 多模态感知 ｜ **C** 编排与工具层 ｜ **D** 评测与归因 ｜ **E** 部署与可观测性 ｜ **F** 集成与交付（D、F 为同一人）；**组长** 为分工表外的统筹角色。全文以代号指代成员。

## 1. 这个项目在做什么

电商售后里"能不能退换"是多条件组合判断：用户发来一张破损照片 + 一句话诉求，客服要同时核对**订单指向的商品 → 商品所属品类 → 该品类适用的售后规则 → 规则里的时间窗口与破损标准**。四个条件都成立才能给结论。

直接把政策文本丢给大模型有三个结构性缺口：检索单元是文本块而不是关系路径（条件是否"同时成立"无从约束）、图片标签游离在检索之外（不参与取哪条规则）、失败不可定位（只知道错，不知道是识别错、跳错边、还是跳数不足）。

本项目的做法是用 **Neo4j 存售后知识图谱**，让"商品→品类→规则→时间窗口/破损标准"成为一条可查询、可比对、可复现的路径；用 LangGraph 把链路拆成显式节点；用过程级指标（路径是否正确、跳数是否走全、模态条件是否进入查询、工具调用顺序）做失败归因。

三个研究问题：**P1** 知识怎么组织成可多跳遍历的图；**P2** 图片标签怎么变成检索过滤条件；**P3** 怎么让每条失败样本落到具体节点与具体跳。

分层：数据层（Neo4j + 订单 mock）→ 编排层（LangGraph 五节点）→ 服务层（FastAPI `/chat`）→ 可观测层（Prometheus/Grafana）。本仓库目前覆盖**数据层**（A 侧）的全部交付。

## 2. 仓库现状与目录

```
.
├── README.md                 本文件：项目说明 + 接手指南
├── Q&A.md                    环境/运行/接口/验收的高频问答（含演示口令与取舍）
├── confirm_list.md           需要与 B/C/D/E/组长确认的口径清单（v1.1 版）
├── .env                      Neo4j 连接配置（含本机演示口令，按团队约定入库）
├── .gitignore
├── requirements.txt          依赖汇总（锁定具体版本）
├── graph/                    ★ A 侧核心：图谱与数据工程
│   ├── schema.cypher         6 节点 / 5 关系 / 3 唯一约束 / 2 索引
│   ├── neo4j_schema.md       Schema 说明（31 属性、关系、跳数、枚举、契约对齐）
│   ├── init_graph.py         一键建图（--wait / --reset / --report / --log-dir）
│   ├── verify_week2.py       w2 16 项机器校验（计数/孤立/覆盖/外键/约束/幂等读）
│   ├── retrieval.py          w2 检索节点：四字段 + rule_evidence，E02 降级
│   ├── docker-entrypoint.sh  容器 entrypoint（等库→建 schema→灌数→校验→报告）
│   ├── requirements.txt
│   ├── seed/                 categories / products / rules / windows / standards / orders + check_seed.py
│   ├── queries/              q_rule_1..3 + q_window + q_evidence + query_notes.md
│   ├── baseline/             w2 纯向量基线（建索引/查询/批量跑/索引文件）
│   └── logs/                 运行日志（.gitignore 排除）
├── eval/                     w2：路径核验与验收演示（A 侧产出，D 侧的任务副本只读）
│   ├── input/tasks.json      组长标注的只读副本（sha256 记录在 path_check.json）
│   ├── path_check.py|md|csv|json   20 条 gold_path 逐条核验
│   ├── a2_acceptance_demo.py  w2 验收一键演示（10 项）
│   └── vector_baseline_*.jsonl|json 基线批量结果
├── deploy/                   w2：容器初始化对接（给 E 合并用）
│   ├── docker-compose.a2.yml neo4j + init-data 最小示例
│   ├── init_data.py          容器内入口（转交 init_graph.py，退出码一致）
│   └── logs/                 容器内建图日志
└── docs/
    ├── graph_report.md       建图报告（脚本生成，含截图索引与订单窗口覆盖）
    ├── screenshots/          w1（20261128）与 w2（20261206）验收截图，见该目录 README
    ├── week1_selfcheck_yanghaobo.md  w1 自查表
    ├── selfcheck_yanghaobo.md        w2 自查表
    ├── a_response_to_c.md    给 C 的字段/证据/窗口外口径问答
    ├── a2_acceptance_demo.md 给组长的 10 分钟演示手册
    ├── container_init.md     w2 容器初始化说明（给 E）
    ├── container_report.md   w2 容器内建图报告（历史证据）
    └── vector_baseline.md    纯向量基线的切片、字段、命中率、第 3 周调用
```

第 2 周起 B 的 `vision/`、C 的 `orchestrator/`、E 的 `api/`、D 的 `eval/` 会并入同级目录。

## 3. 图谱数据模型

**6 类节点**：`Product`、`Category`、`Rule`、`Window`、`Standard`、`Order`（共 31 个属性）。

**5 类关系**（方向固定）：

```
(:Product)-[:BelongsTo]->(:Category)   商品属于品类
(:Category)-[:AppliesTo]->(:Rule)      品类适用规则
(:Rule)-[:HasWindow]->(:Window)        规则包含时间窗口
(:Rule)-[:HasStandard]->(:Standard)    规则包含破损标准
(:Order)-[:RefersTo]->(:Product)       订单指向商品
```

**跳数口径**（与 `gold_hops`、`state.hops` 三处一致）：

| 路径 | hops | 节点数 | 何时返回 |
| --- | --- | --- | --- |
| 商品 → 品类 → 规则 → 时间窗口 | 3 | 4 | 窗口外；或破损类型未被该规则标准覆盖 |
| 商品 → 品类 → 规则 → 破损标准（不取窗口） | 3 | 4 | 契约保留形状，本项目不单独使用 |
| 商品 → 品类 → 规则 → 窗口 → 破损标准 | 4 | 5 | 窗口内且破损类型命中标准 |

**冻结枚举**（逐字一致，不加空格）：

- `Rule.decision` / `Rule.outside_window_decision` ∈ `可退换` / `不可退换` / `需人工`
- `Standard.damage_type` ∈ `裂痕` / `污渍` / `缺件` / `包装破损` / `无明显破损`

**当前数据规模**：5 品类 / 10 商品 / 3 套规则 / 3 个窗口 / 7 条标准 / 10 笔演示订单 → **38 节点 / 33 关系**（结构 28 + 订单 N；关系 23 + N）。

| 品类 | 商品 | 规则 | 标准 |
| --- | --- | --- | --- |
| `C_MOBILE` 手机数码 | P001、P002 | R1 可退换，7 天 | 裂痕、缺件、包装破损、污渍 |
| `C_APPLIANCE` 家用电器 | P003 空调、P004 洗衣机 | R2 需人工，15 天 | 无明显破损（其余类型交人工检测） |
| `C_APPAREL` 服饰鞋包 | P005 卫衣、P006 夹克 | R3 不可退换，7 天 | 污渍、缺件 |
| `C_DIGITAL` 电脑办公 | P007、P008 | 无规则 | —（E02 样本） |
| `C_FRESH` 生鲜果蔬 | P009、P010 | 无规则 | —（E02 样本） |

主键生成规则：`Window.window_id = W_<rule_id>`；`Standard.standard_id = S_<rule_id>_<slug>`，slug 为 `裂痕→crack / 污渍→stain / 缺件→missing / 包装破损→pkg / 无明显破损→none`（`pkg` 与 D2-1 标注的 `S_R1_pkg` 对齐）。标准按规则实际条款裁剪，**不强制每条规则覆盖 5 类**——R2 只有"无明显破损"，其余类型走人工检测，这是设计而非缺漏。

## 4. 五分钟跑通

前置：Docker（`neo4j:5.26-community`）+ Python 3.11。

```bash
# 1) 起 Neo4j（口令就是 .env 里那个）
docker run -d --name neo4j-zmt -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/[REDACTED_LOCAL_CREDENTIAL] neo4j:5.26-community

# 2) 装依赖
python -m pip install -r requirements.txt

# 3) 校验种子（不连库）
python graph/seed/check_seed.py        # 10 项 PASS，退出码 0

# 4) 建图
python graph/init_graph.py --reset     # 38 节点 / 33 关系，孤立节点 0，规则覆盖 3/3

# 5) 机器校验 + 检索自测
python graph/verify_week2.py           # 16/16 PASS
python graph/retrieval.py --self-test  # 10/10 PASS

# 6) 浏览器验证
#    http://localhost:7474  账号 neo4j，口令见 .env
CALL db.schema.visualization()         # 应画出 6 节点 5 关系
```

跑一条查询与一次检索：

```cypher
:param product_id => 'P001'
// 粘贴 graph/queries/q_rule_1.cypher 全文 → hops=3、rule_ids=['R1']
```

```bash
python graph/retrieval.py --product-id P001 --damage-types 裂痕 --signed-days 3
# → hops=4，rule_evidence.standard_id=S_R1_crack
python eval/path_check.py               # 20 条 gold_path 核验：20/20 通过
```

## 5. 常用命令

| 场景 | 命令 |
| --- | --- |
| 静态校验种子 | `python graph/seed/check_seed.py [--verbose]` |
| 全量重建（幂等） | `python graph/init_graph.py --reset` |
| 增量刷新 | `python graph/init_graph.py` |
| 只校验不灌数 | `python graph/init_graph.py --verify-only` |
| 等库就绪再灌（容器用） | `python graph/init_graph.py --wait 180 --reset` |
| 日志换目录 | `python graph/init_graph.py --reset --log-dir deploy/logs` |
| 16 项机器校验 | `python graph/verify_week2.py [--json docs/verify_week2.json]` |
| 检索节点自测 | `python graph/retrieval.py --self-test` |
| 单次检索 | `python graph/retrieval.py --product-id P001 --damage-types 裂痕,缺件 --signed-days 3` |
| 路径核验 | `python eval/path_check.py` |
| 建向量索引 | `python graph/baseline/build_index.py` |
| 基线批量跑 20 条 | `python graph/baseline/run_tasks.py` |
| 基线单条查询 | `python graph/baseline/query.py --query "手机屏幕裂了能退吗" --top-k 5` |
| 验收一键演示 | `python eval/a2_acceptance_demo.py` |

退出码统一：`0` 成功 / `1` 数据错误（csv 缺列、外键悬空、枚举写错、规则缺窗口或标准）/ `2` 连接失败（口令错、容器没起、驱动没装）。所有脚本支持 `--help`。

## 6. 对外接口

### 6.1 图谱检索（A → C）

```python
from graph.retrieval import retrieve, retrieve_path, graph_retrieve

retrieve(product_id="P001", damage_types=["裂痕"], signed_days=3, category_id="C_MOBILE")
# → path_nodes / path_rels / hops / rule_ids / category_id / rule_evidence / error  共 7 键
retrieve_path(...)       # 同上但去掉 error，正好是 C 的 validate_path 接受的 6 键
graph_retrieve(state)    # 契约 §4.3：state 入参出参，只写自己字段
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `path_nodes` | `array<string>` | `Type:id`，如 `["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1"]` |
| `path_rels` | `array<string>` | 关系类型名，长度 = `len(path_nodes) - 1` = `hops` |
| `hops` | `int` | 只 3/4；`节点数 = hops + 1` |
| `rule_ids` | `array<string>` | 升序 |
| `category_id` | `string \| null` | 从路径回填 |
| `rule_evidence` | `object \| null` | v1.1 §8.1：`standard_id / damage_type / is_non_human / threshold`；为 `null` 时 `decide` 必须转 `需人工` |
| `error` | `string \| null` | 查不到规则 → `E02`，四字段 `[]`/`0`，不抛异常、不 500 |

`signed_days` 影响跳数：窗口外只回 3 跳窗口路径（不取标准）；窗口内命中标准回 4 跳。

### 6.2 窗口外结论（A → C）

`Rule` 上新增 `outside_window_decision`（第 2 周按 D2-1 口径统一为 **`不可退换`**，与 t_004 / t_015 标注一致），`q_window.cypher` 会一并返回。C 的 `decide` 在 `signed_days > window.days` 时直接取该值，**不要在代码里硬编码业务结论**。

**判定优先级（C 侧实现时必须按这个顺序）**：
1. `signed_days > window.days` → 取 `outside_window_decision`（当前 `不可退换`）；
2. 窗口内且 `rule_evidence` 非空 → 按标准判；
3. 窗口内且 `rule_evidence = null`（破损类型未被标准覆盖）→ `需人工`。
注意：`rule_evidence=null` 在"窗口外"和"标准未覆盖"两种情况下都会出现，不能一律当"需人工"。

### 6.3 纯向量基线（A → D，第 3 周对照组）

`graph/baseline/`：7 个规则文本块（`chunk_id / rule_id / text / damage_type`），`char-ngram-tfidf` 向量化（无需 GPU/模型下载），`top-k = 5` 返回 `chunks + score`。同一批 20 条任务的指标：`hit@1 9/16`、`hit@5 12/16`、`MRR 0.6187`（只统计有规则的 16 条）。调用与限制见 `docs/vector_baseline.md`。

## 7. 验收对照

### 7.1 第 1 周（A-1～A-4、X-1）

| 编号 | 交付物 | 位置 | 现场怎么验 |
| --- | --- | --- | --- |
| A-1 | 图谱 Schema | `graph/schema.cypher`、`graph/neo4j_schema.md` | 空库执行零报错；`db.schema.visualization()` 出 6 节点 5 关系；抽 5 个属性与 `keys(n)` 对表 |
| A-2 | 种子数据 | `graph/seed/*.csv`、`check_seed.py` | `check_seed.py` 看 PASS；抽 2 条规则走"商品→品类→规则→窗口" |
| A-3 | 三条查询 | `graph/queries/q_rule_1..3.cypher`、`query_notes.md` | 各跑一次核 4 个字段与 hops；P999 看 0 行 |
| A-4 | 一键建图 + 报告 | `graph/init_graph.py`、`docs/graph_report.md` | `--reset` 计时；报告数字与 `MATCH` 计数一致 |
| X-1 | 仓库规范 | 本文件、`Q&A.md`、`.gitignore`、`requirements.txt` | 自查表四段；`git log` 有 ≥3 次带 `[A]` 的提交 |

> 第 1 周的数字（33 节点 / 28 关系、9 条标准、3 笔订单）已被第 2 周按 D2-1 对齐后的口径替代（38/33、7 条标准、10 笔订单）；w1 报告与截图保留作为当周汇报证据，不作为当前数据口径。

### 7.2 第 2 周（A2-1～A2-6、X2-1）

| 编号 | 交付物 | 位置 | 实测 |
| --- | --- | --- | --- |
| A2-1 | 检索节点（路径化返回） | `graph/retrieval.py`、`q_window`/`q_evidence`、`query_notes.md` | 自测 10/10；P999→E02；两次一致；多标签取最严重 |
| A2-2 | 订单扩到 10 笔 | `graph/seed/orders.csv`、`check_seed.py` | 10 项 PASS；R1/R2/R3 窗口内外 + 7/15 天边界全覆盖 |
| A2-3 | 完整性校验与报告 | `graph/verify_week2.py`、`docs/graph_report.md` | 16/16 PASS；38 节点/33 关系；孤立 0；覆盖 3/3 |
| A2-4 | 纯向量基线 | `graph/baseline/`、`docs/vector_baseline.md` | 7 chunk；top-5 每条带 rule_id；20 条同批跑通 |
| A2-5 | 容器内初始化 | `graph/init_graph.py`、`deploy/`、`docs/container_init.md` | compose up 自动灌数；两次 `--reset` 幂等；口令只读环境变量 |
| A2-6 | 标注路径核验 | `eval/path_check.py|md|csv|json` | **20/20 通过**（按 D2-1 对齐 seed 后） |
| X2-1 | 环境与自检 | `requirements.txt`、`docs/selfcheck_yanghaobo.md` | 依赖锁定 `neo4j==5.28.8`、`python-dotenv==1.2.4` |

### 7.3 跨成员一致性 4 项

枚举 5 值（`standards.csv` 逐字）、state 四字段（`query_notes.md`）、跳数 3/4（契约 §3.1）、返回结构（固定四字段）——A 侧均已对齐，待 C/D 会签。

## 8. 已知限制与口径

1. 图谱是自制演示数据，不代表真实平台售后政策；接真实业务要换规则口径并重标评测集。
2. `orders.csv` 不在 w1 验收清单规定的 5 张表内，是可选演示数据；不提供时 `Order` 节点为空。
3. **标准按规则实际条款裁剪**：R2 只有"无明显破损"，因此家电的裂痕/包装破损/缺件/污渍都返回 3 跳 + `rule_evidence=null`，由 `decide` 转"需人工"。这是 D2-1 标注的口径，不是缺漏。
4. 窗口外结论统一为 `不可退换`（`Rule.outside_window_decision`），与 D2-1 的 t_004 / t_015 标注一致；C 取字段值，不硬编码。
5. `C_DIGITAL`、`C_FRESH` 无规则，P007–P010 是 E02 样本；20 条标注里 E02 共 4 条。
6. 仓库里的 `.env` 带本机演示口令（团队约定入库）；不是生产凭据，公开仓库能直接看到，验收若按"仓库无密钥"字面检查会命中，答复口径见 `Q&A.md`。
7. 截图是"当周汇报"用的证据：`docs/screenshots/` 里 20261128 属 w1（33/28 口径）、20261206 属 w2（40/35 口径）；D2-1 对齐后当前口径是 38/33，最终统一截图在项目收尾时重拍。
8. 基线使用 `char-ngram-tfidf` 而非嵌入模型：为了第 3 周"只切换检索层"的对照实验公平（无 GPU、无模型额度依赖）；指标偏低是数据规模小 + R2 只有 1 条标准所致，不是实现错误。

## 9. 给接手的人

**第一天做什么**：按第 4 节跑通 → 打开 `docs/selfcheck_yanghaobo.md` 看哪些没做 → 翻 `confirm_list.md` 看哪些口径悬着 → 再动代码。

**读文件顺序**：

1. 本文第 1、3、6 节 —— 项目在解决什么、图长什么样、对外给什么；
2. `graph/neo4j_schema.md` —— 31 个属性、关系方向、跳数、枚举、契约对齐；
3. `graph/queries/query_notes.md` —— 四字段、真实输出、空结果语义、`rule_evidence`、与 w1 的差异；
4. `docs/graph_report.md` —— 当前库里的真实数字与订单窗口覆盖；
5. `Q&A.md` —— 遇到的坑基本都在里面。

**常见故障**：

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `AuthError` | 容器口令与 `.env` 不一致 | 用 `Q&A.md` 的 `ALTER USER` 命令把容器口令改成 `.env` 里的值 |
| `ServiceUnavailable` | 容器没起好 | `docker ps`；Neo4j 首次启动需 20～40 秒；容器内用 `bolt://neo4j:7687`，本机用 `localhost` |
| `NEO4J_PASSWORD 未配置` | `.env` 丢了 | `git checkout HEAD -- .env` |
| check_seed 第 3 项 FAIL | rules.csv 少了 `outside_window_decision` 列 | 按 `graph/seed/rules.csv` 的 6 列重建 |
| check_seed 第 6 项 FAIL | 枚举写成"破损""裂痕破损"等 | 只 5 个冻结值 |
| 查询 0 行但不是坏事 | 该品类无规则（P007–P010） | 属 E02，正常 |
| 路径核验不通过 | 商品/品类/标准 ID 与 seed 不一致 | 跑 `python eval/path_check.py` 看断点 |
| 报告数字与 Browser 不一致 | 用的是旧报告 | `python graph/init_graph.py --reset` 重新生成 |
| 空库跑 demo，第①段 3 条查询 FAIL | 空库没数据（demo 灌数段在后面） | 现已自动：`a2_acceptance_demo.py` 会先检测空库并灌数；手动则先跑 `init_graph.py --reset` |

**不要做的事**：不要手改 `docs/graph_report.md` 与 `eval/path_check.md` 的数字（重跑会覆盖）；不要给 `Standard` 加第 6 种 `damage_type`；不要在 C 的 `decide` 里硬编码业务结论（窗口外取 `outside_window_decision`）；不要把 `.env` 的口令换成真实凭据。

## 10. 变更记录

| 日期 | 版本 | 变更 | 影响 |
| --- | --- | --- | --- |
| 2026-11-28 | 1.0 | w1：Schema、种子数据、三条查询、一键建图与报告 | 建立路径化检索 |
| 2026-11-29 | 1.0.1 | 按契约 v1.0 把 `path_nodes` 改为 `array<string>` | C/D 需按字符串解析 |
| 2026-12-06 | 1.1 | w2：检索节点 + `rule_evidence`、订单 3→10、7 条标准、基线库、容器初始化、路径核验 | **新增可选字段与脚本，四字段不变**，C/D 不需改代码 |
| 2026-12-06 | 1.1.1 | 按 D2-1 标注对齐 seed（`C_APPAREL`、P003/4 家电、P005/6 服饰、`S_*_pkg`、R2 仅 1 条标准）；新增 `outside_window_decision`；路径核验 11/20 → 20/20 | 结构节点 28；`decide` 取窗口外结论；标注口径需两人会签 |

版本号规则（团队约定）：`2.0` 下游要改代码 / `1.1` 加功能 / `1.0.1` 修 bug。
