# Q&A · 常见问题与标准答案

> 用途：验收现场被问、队友接手、新人复现，都先翻这里。
> 维护人：A（图谱与数据工程）　|　更新：2026-12-06　|　配套文档：`README.md`、`confirm_list.md`、`graph/queries/query_notes.md`

> **角色代号说明**（对应《分工说明总览表_调整版》）：**A** 图谱与数据工程 ｜ **B** 多模态感知 ｜ **C** 编排与工具层 ｜ **D** 评测与归因 ｜ **E** 部署与可观测性 ｜ **F** 集成与交付（D、F 为同一人）；**组长** 为分工表外的统筹角色。全文以代号指代成员。

---

## 一、环境与运行

### Q1. Neo4j 的地址、账号、口令是什么？

| 项 | 值 |
| --- | --- |
| 本机 URI | `bolt://localhost:7687`（Browser `http://localhost:7474`） |
| 容器内 URI | `bolt://neo4j:7687`（compose 服务名） |
| 账号 / 口令 | `neo4j` / `[REDACTED_LOCAL_CREDENTIAL]` |
| 数据库 | `neo4j` |

四项写在仓库根目录 `.env`。`.env` 按团队约定**入库**，目的是队友 clone 下来就能跑；它是本机 docker 演示口令，不是生产凭据。

### Q2. 为什么 `.env` 入库？验收清单不是要"仓库无明文口令"吗？

这是第 1 周就定下、第 2 周明确不反转的取舍：队友还没有统一仓库，开箱即用优先。验收若按 X2-1 字面检查会命中 `NEO4J_PASSWORD=`，统一答复口径：

- 这是**本机 docker 演示容器的口令**，不指向任何真实系统，无其他凭据；
- 如组长仍要求清空，把 `.env` 的值改回 `change_me` 即可，30 秒，不影响其他交付；
- **注意**：公开仓库的历史里已经有这个值，真要收紧就换一个新演示口令并重建容器，光改文件不够。

### Q3. 改了 `NEO4J_AUTH` 为什么登录还是旧口令？

`NEO4J_AUTH` 只在**数据卷为空时**初始化一次。已经跑过的容器改环境变量无效，直接改库里的用户口令：

```bash
docker exec -it neo4j-zmt cypher-shell -u neo4j -p 旧口令 \
  "ALTER CURRENT USER SET PASSWORD FROM '旧口令' TO '[REDACTED_LOCAL_CREDENTIAL]'"
```

或删容器重建（数据会丢，但种子可一键重灌）。

### Q4. 端口 7474/7687 被占用怎么办？

`docker ps --filter publish=7474` 看是谁占的。已有 Neo4j 就复用，别再起第二个；要共存就映射 `-p 7475:7474 -p 7688:7687`，并把 `.env` 的 `NEO4J_URI` 改成对应端口。

### Q5. 一定要 Docker 吗？

不一定。Neo4j Desktop 或本地 5.x 都行，URI 是 `bolt://localhost:7687` 即可。镜像固定 `neo4j:5.26-community`，不要 `latest`。

### Q6. 跑一次多久？能重复跑吗？

| 命令 | 耗时 | 幂等 |
| --- | --- | --- |
| `check_seed.py` | <1 s（不连库） | 只读 |
| `init_graph.py --reset` | 0.5～3.5 s（10 笔订单） | 是，连跑两次 38/33 不变 |
| `verify_week2.py` | <1 s | 只读 |
| `retrieval.py --self-test` | 1～2 s | 只读 |
| `path_check.py` | 2～4 s | 只读 tasks.json，会重写结果文件 |
| `baseline/build_index.py` + `run_tasks.py` | <2 s | 是 |

### Q7. `--reset` 会不会删别人的数据？

不会。先 `CALL db.labels()` 取现有标签，与本项目 6 类标签（Product/Category/Rule/Window/Standard/Order）求交，只 `DETACH DELETE` 交集内节点，并逐类打印删除数量。

### Q8. 脚本退出码含义？

`0` 成功；`1` 数据错误（csv 缺列/外键悬空/枚举写错/规则缺窗口或标准）；`2` 连接失败（口令错、容器没起、驱动没装）。跑批脚本直接判 `$?`。

### Q9. 为什么容器里能连、本机连不上（或反过来）？

容器内走服务名 `bolt://neo4j:7687`，本机走 `bolt://localhost:7687`。`.env` 里写的是本机值；compose 的 `init-data` 服务用 `environment: NEO4J_URI: bolt://neo4j:7687` 覆盖。两套值都对，别混用。

### Q10. 依赖版本？

`neo4j==5.28.8`、`python-dotenv==1.2.4`（锁定具体版本，X2-1 要求）。基线只用标准库，不需要 pandas / sentence-transformers / torch。

---

## 二、数据模型与口径

### Q11. 现在有多少数据？

5 品类 / 10 商品 / 3 套规则 / 3 个窗口 / **7 条标准** / 10 笔订单 → **38 节点 / 33 关系**（结构 28 + 订单 N，关系 23 + N）。

### Q12. 第 1 周写的是 33 节点 / 28 关系，第 2 周清单又写 40/35，现在怎么是 38/33？

三个数各有出处：

| 数字 | 口径 |
| --- | --- |
| 33/28 | 第 1 周：9 条标准 + 3 笔订单（23+9 结构关系略算作 25+3） |
| 40/35 | 第 2 周中期：9 条标准 + 10 笔订单 |
| **38/33** | **当前**：按 D2-1 标注对齐后 7 条标准 + 10 笔订单（28+10 / 23+10） |

验收以 **38/33** 为准；清单上的 33/28 是第 1 周口径，建议组长改字。

### Q13. 为什么标准只有 7 条？每条规则不是该有 5 类破损吗？

**标准按规则的实际条款裁剪，不强制覆盖 5 类。** 当前：

- R1 手机：裂痕、缺件、包装破损、污渍（4 条）
- R2 家电：只有"无明显破损"（1 条）——家电外观问题走**人工检测**，规则结论就是"需人工"，不需要用标准去判非人为
- R3 服饰：污渍、缺件（2 条）

这是 D2-1 标注的口径：家电的裂痕/包装破损/缺件/污渍样本，`gold_hops` 都是 3（只到窗口），说明标注方也认为"不需要取标准"。如果哪天要改"每条规则 5 类全覆盖"，20 条标注的 hops 会集体变化，属 v2.0 级变更。

### Q14. 为什么品类叫 `C_APPAREL` 而不是第 1 周的 `C_CLOTHING`？

D2-1 的 `gold_path` 用 `C_APPAREL`。第 2 周按"标注为准"对齐 seed，改名并调整了商品归属。第 1 周的 `C_CLOTHING` 只保留在历史截图与 w1 文档里。

### Q15. 为什么商品变成空调/洗衣机/卫衣/夹克了？

同上：D2-1 的 query 写的是"空调外壳有裂痕""卫衣上有大片油渍"，标注是评测基准，所以把 P003/P004 改成家电、P005/P006 改成服饰。P001/P002 仍是手机，P007–P010 仍是电脑/生鲜（无规则，作 E02 样本）。

### Q16. `S_R1_pkg` 为什么不是 `S_R1_package`？

`standard_id = S_<rule_id>_<slug>`，slug 表为 `裂痕→crack / 污渍→stain / 缺件→missing / 包装破损→pkg / 无明显破损→none`。`pkg` 与 D2-1 标注逐字对齐。改 slug 会同时影响 6 个 `gold_path`，不要单独动。

### Q17. 跳数到底怎么算？3 跳和 4 跳分别什么时候出？

| 场景 | hops | 路径 |
| --- | --- | --- |
| 窗口外（`signed_days > window.days`） | 3 | 商品→品类→规则→窗口 |
| 破损类型未被该规则标准覆盖 | 3 | 商品→品类→规则→窗口（`rule_evidence=null`） |
| 窗口内且命中标准 | 4 | 商品→品类→规则→窗口→标准 |
| 商品不存在 / 品类无规则 / 缺窗口 | 0 | 空数组 + `error=E02` |

不变量：`节点数 = hops + 1`、`len(path_rels) = hops`。第 4 跳的起点是 Rule（`Rule-[:HasStandard]->Standard`），`path_nodes` 记的是访问顺序。

### Q18. `signed_days` 谁算？

订单侧（C 的 `order_query`）按"今天 − 签收日"算好写进 `order_info.signed_days`。演示数据里为了可复现，`check_seed.py` 与报告用 `.env` 的 `DEMO_REFERENCE_DATE=2026-11-28` 作参考日；真实链路中由订单系统给。

### Q19. 窗口外为什么是"不可退换"？

D2-2 定稿口径：签收超过窗口即不在退换范围内，直接给"不可退换"，不再判断破损是否非人为。落实为 `Rule.outside_window_decision = 不可退换`（3 条规则都是），C 的 `decide` 取这个值，不要在代码里写死逻辑。

这与 D2-1 的 t_004、t_015（窗口外 + `gold_answer=不可退换`）完全一致，标注不需要改。

**判定优先级（C 侧实现时必须按这个顺序）**：
1. `signed_days > window.days` → 取 `outside_window_decision`（当前 `不可退换`）；
2. 窗口内且 `rule_evidence` 非空 → 按标准判；
3. 窗口内且 `rule_evidence = null`（破损类型未被标准覆盖）→ `需人工`。
注意：`rule_evidence=null` 在"窗口外"和"标准未覆盖"两种情况下都会出现，不能一律当"需人工"。

### Q20. 一张图多标签怎么处理？

`pick_damage_type()` 按 `缺件 > 包装破损 > 裂痕 > 污渍 > 无明显破损` 取最严重的一个去检索。B 侧如果返回多标签，顺序不影响结果，但建议把最严重的放第 0 位，方便日志对照。

---

## 三、检索节点与接口

### Q21. `retrieve()` / `retrieve_path()` / `graph_retrieve()` 有什么区别？

| 函数 | 返回 | 给谁用 |
| --- | --- | --- |
| `retrieve(...)` | 7 键（含 `error`） | 直接要结果的脚本、编排层写 `state["error"]` |
| `retrieve_path(...)` | 6 键（去掉 `error`） | 喂给 C 的 `validate_path`（它会把多余键判为不合法） |
| `graph_retrieve(state)` | 写回 state 的 6 个字段 | 契约 §4.3 的节点形态 |

### Q22. 查不到规则会怎样？

返回 `path_nodes=[]`、`path_rels=[]`、`hops=0`、`rule_ids=[]`、`category_id=null`、`rule_evidence=null`、`error="E02"`，不抛异常、不 500。C 看到 `error` 非空就把 `decision` 置 `需人工`。

### Q23. `rule_evidence` 是什么？什么时候为 null？

v1.1 §8.1 新增字段：`{standard_id, damage_type, is_non_human, threshold}`。只有 4 跳命中标准时才有值；3 跳（窗口外或标准未覆盖）一律 `null`。

**注意**：v1.1 原文写"`null` 时 `decide` 一律给需人工"，但窗口外现在有独立结论（`outside_window_decision=不可退换`），所以要先判窗口再判证据：

**判定优先级（C 侧实现时必须按这个顺序）**：
1. `signed_days > window.days` → 取 `outside_window_decision`（当前 `不可退换`）；
2. 窗口内且 `rule_evidence` 非空 → 按标准判；
3. 窗口内且 `rule_evidence = null`（破损类型未被标准覆盖）→ `需人工`。
注意：`rule_evidence=null` 在"窗口外"和"标准未覆盖"两种情况下都会出现，不能一律当"需人工"。

这条优先级需要 D 在 v1.2 的 §8.1 里补一句，否则 C 按字面实现会把窗口外样本判成"需人工"。

### Q24. `is_non_human` 能证明用户是自己摔的吗？

不能。它是**规则属性**（"这条规则把这类破损视为非人为"），不是本次实际成因的确认。所以 4 跳命中 + `is_non_human=true` 只说明"规则覆盖且非人为"，还要叠加窗口与阈值；证据不足时按 `需人工`。

### Q25. 命中 Standard 就等于满足 threshold 吗？

不等于。`threshold` 是文字口径（"长度≥5mm 或影响显示"），视觉契约只给 `damage_types/severity/confidence/bbox`，无法验证实际长度。演示模式可以按"标签命中≈标准匹配"处理并在 reason 里标注假设；严格模式应转 `需人工`。C 的 `strict 4/12` 与 `demo 12/12` 的差异就来自这里。

### Q26. 为什么"标准未覆盖"不是 E02？

E02 是"这条商品/品类没有可用规则"；标准未覆盖是"规则存在，但该破损类型不在条款里"，路径仍是 3 跳、`rule_ids` 有值，由 `decide` 走人工。混用会让评测把"规则判不了"记成"图谱错"。

### Q27. 四条 query 之外为什么还有 `q_window` / `q_evidence`？

`q_rule_1..3` 只负责四字段路径（契约固定返回 4 个字段）。窗口天数、`outside_window_decision`、标准明细不在四字段里，用两个辅助查询单独取，避免把契约字段撑爆。

### Q28. 同一输入两次结果会变吗？

不会。查询都带 `ORDER BY rule_id`（必要时加 `damage_type`），多行时按 `rule_id` 排序取首条；自测里有"两次结果完全一致"的用例。

---

## 四、向量基线与对照实验

### Q29. 基线为什么不用嵌入模型？

为了第 3 周"只切换检索层"的对照实验公平：同一批任务、同一视觉模型、同一提示模板，唯一差异是检索层。`char-ngram-tfidf` 无 GPU、无模型额度、结果可复现；换成嵌入模型会引入"模型不同"这个混淆变量。

### Q30. 为什么只有 7 个 chunk？

一个 chunk = 一条规则条款（rule + window + standard 拼成的文本块），按标准条目切。7 条标准 → 7 个 chunk。R2 只有 1 条标准，所以家电类问题在基线里几乎召不回正确规则——这正是"纯向量检索在条件组合场景吃亏"的实证。

### Q31. hit@1 9/16、hit@5 12/16、MRR 0.6187 怎么算的？

只统计 `gold_path` 含 Rule 的 16 条（4 条 E02 样本不参与）。hit@k = 前 k 个 chunk 里出现 `gold` 的 `rule_id`；MRR = 首次命中的倒数排名平均。逐条结果在 `eval/vector_baseline_top5.jsonl`。

### Q32. `graph/baseline/index.json` 能删吗？

能，`python graph/baseline/build_index.py` 可重建（秒级）。保留是为了第 3 周对照实验"不重建、只查询"，保证两边看到同一份索引。

### Q33. 第 3 周怎么调？

```python
from graph.baseline.query import search
search("手机屏幕裂了能退吗", top_k=5)   # → [{"chunk_id","rule_id","damage_type","text","score"}, ...]
```

与 GraphRAG 组共用 `eval/tasks.json`，只替换检索层，其余（视觉、提示、输出格式）保持不变。限制见 `docs/vector_baseline.md` §7。

---

## 五、容器与部署

### Q34. compose 起不来，报 `NEO4J_PASSWORD is missing a value`？

`docker compose` 的变量插值只看**compose 文件所在目录**的 `.env`，不看仓库根目录。`deploy/docker-compose.a2.yml` 在 `deploy/` 下，所以要么：

```bash
cp ../.env .env           # 在 deploy/ 目录里放一份
cd deploy && docker compose -f docker-compose.a2.yml up -d
```

要么在仓库根用 `docker compose --env-file .env -f deploy/docker-compose.a2.yml up -d`，并注意服务里的 `env_file: .env` 是相对 compose 文件解析的。这是第 2 周实测踩到的坑，E 合并时优先把 compose 放仓库根。

### Q35. `init-data` 会重复灌数吗？

不会。`init_graph.py --reset` 幂等，`init-data` 每次 `up` 都会跑一遍"清本项目标签→建 schema→灌数→校验"，结果稳定 38/33。它是一次性服务（`restart: no`），跑完退出 0。

### Q36. 容器里没有 `pip`/没网怎么办？

`init-data` 的命令里带 `pip install --no-cache-dir -r graph/requirements.txt`，首次需要网络。离线环境可以预先把 `neo4j==5.28.8` 与 `python-dotenv==1.2.4` 打进镜像，或在宿主装好后用 volume 挂载。E 整合时建议做成自定义镜像。

### Q37. `docker-entrypoint.sh` 能直接跑吗？

能，已加执行位（`chmod +x`）。它读取 `NEO4J_WAIT_SECONDS` / `REPORT_PATH` / `LOG_DIR` / `INIT_RESET` 四个环境变量，不传就用默认值（`graph/logs`、`docs/graph_report.md`、不 reset）。

### Q38. `down -v` 之后要做什么？

`docker compose up -d` 即可恢复：`init-data` 会在 neo4j healthy 后自动建 schema + 灌数，10 分钟内可查（实测 3 秒级）。

---

## 六、评测与标注

### Q39. `eval/input/tasks.json` 和 `eval/tasks.json` 是两份？

`eval/input/tasks.json` 是 A 侧**只读副本**（sha256 记录在 `path_check.json`），用于基线批量跑与路径核验；主库的 `eval/tasks.json` 以 D/组长定稿为准，**不要用副本覆盖它**。

### Q40. 路径核验怎么从 9/20 变成 20/20 的？

第 2 周中期核验发现标注与 seed 是两套目录（标注假设 P003/P004 是空调洗衣机、P005/P006 是卫衣夹克、品类 `C_APPAREL`、标准 `S_R1_pkg`），11 条不通过。按组长要求"以标注为准"对齐 seed（改商品名与品类、补 R1 污渍与 R3 缺件标准、slug 改 `pkg`、R2 只留"无明显破损"），重跑后 **20/20**，hops 分布 `4:8 / 3:8 / 0:4` 与 gold 完全一致。

### Q41. 对齐 seed 会不会影响第 1 周验收？

第 1 周的报告与截图是"当周汇报"证据，保留原样、不重拍；当前数据口径以 `docs/graph_report.md`（38/33）为准，README 第 7.1 节已说明。最终项目收尾时统一截图。

### Q42. E02 的 4 条样本为什么没有 `product_id`？

t_017–t_020 的 `gold_path` 为空（E02），标注里没写商品，所以只能按品类级复核。若要在评测里定位到商品，建议 `gold_conditions` 增可选 `product_id`——这是 D 侧字段变更，A 不擅自加。

### Q43. 窗口外样本的答案冲突怎么处理的？

**已解决**：D2-2 定稿"窗口外→不可退换"，`outside_window_decision` 三条规则统一为 `不可退换`，与 t_004、t_015 标注一致，20 条标注无需改动。若以后策略改成"转人工"，只改 `graph/seed/rules.csv` 的该列并重灌，不改代码。

### Q44. `verify_week2.py` 16 项都查什么？

节点逐类计数（6 类）、节点/关系合计（28+N / 23+N）、孤立节点 0、规则窗口与标准覆盖 3/3、订单外键 0 悬空、`pay_time` 全部含时区、3 约束 + 2 索引、同会话两次计数一致。

---

## 七、协作与提交

### Q45. 提交规范？

`feat/fix/docs/chore` 前缀 + 中文描述 + **`[A]` 角色代号后缀**，例：`feat: 检索节点与 10 笔订单 [A]`。每人每周 ≥3 次有意义的提交；`git log --oneline` 可查。

### Q46. 交付文件命名？

按群公告：`w<周次><人名><内容><版本>.<后缀>`，如 `w2杨昊博图谱与数据工程1.1.xlsx`。版本：`2.0` 下游要改代码、`1.1` 加功能、`1.0.1` 修 bug。当前 A 侧为 **1.1**（新增 `rule_evidence`、检索节点、基线、订单 10 笔；四字段不变，下游无需改代码）。

### Q47. 第 2 周还有什么没做？

- 接口 v1.1 已读截图（`docs/week2_acceptance/read_v11_yanghaobo.png`）；
- 日报三行（本人不在群里，模板在 `docs/selfcheck_yanghaobo.md` §7）；
- `C_DIGITAL`/`C_FRESH` 补规则（第 3 周可选项，会影响 E02 分布）。

### Q47.1 空库跑 `a2_acceptance_demo.py`，第①段三条查询全 FAIL，是不是脚本坏了？

不是。demo 的三段顺序是"①查询 → ②`--reset` 灌数 → ③基线"，空库里第①段自然 0 行。第 2 周已修：脚本启动时先数节点，为空就先自动 `init_graph.py --reset` 再跑①。旧版本遇到这种情况要先手动 `python graph/init_graph.py --reset`。

同理，`path_check.py`、`retrieval.py` 都要求库里有数据；新容器起来后第一次跑，先灌数。

### Q48. 第 3 周 A 要做什么？

1. 支撑对照实验：基线已就位，按"只换检索层"跑同批 20 条；
2. 牵头"图谱路径错误 / 多跳断裂"两类归因：`eval/path_check.py` 可直接复用来出三态（路径错误 / 断裂 / 正常）；
3. 配合修复后同批复测，出修复前后对比数字。

---

## 八、故障速查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `AuthError: unauthorized` | 口令不一致 | Q3 的 `ALTER USER`，或改 `.env` |
| `ServiceUnavailable` | 容器没起好 / URI 写错 | `docker ps`；容器内 `bolt://neo4j:7687`，本机 `localhost` |
| `NEO4J_PASSWORD 未配置` | `.env` 丢了 | `git checkout HEAD -- .env` |
| `NEO4J_PASSWORD is missing a value` | compose 找不到 `.env` | Q34 |
| check_seed 第 3 项 FAIL | rules.csv 少 `outside_window_decision` 列 | 按 6 列重建 |
| check_seed 第 6 项 FAIL | 枚举写错 | 只 5 个 `damage_type`、3 个 `decision` |
| check_seed 第 7 项 FAIL | 悬空外键 | 按提示行号补上游 |
| `ModuleNotFoundError: neo4j` | 没装依赖 | `pip install -r requirements.txt` |
| Browser 里图是空的 | 没灌数 / 跑了 `--verify-only` | `python graph/init_graph.py --reset` |
| 查询 0 行 | 该品类无规则（P007–P010） | 正常，E02 |
| 路径核验某条不通过 | 断点行会写"哪个节点/边不存在" | 对照 `graph/seed/*.csv` 改标注或改 seed（改 seed 属 v2.0） |
| 基线 hit 很低 | R2 只有 1 条标准，家电类召不回 | 正常，见 Q30 |
