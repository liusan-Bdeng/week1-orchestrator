# A2 验收演示手册（给组长，10 分钟）

> 目的：用一条命令覆盖第二周 A 侧的三条验收要点（A2-1 检索节点 / A2-2 订单 10 笔 / A2-3 完整性校验），
> 再补 A2-4 基线演示。所有数字都来自现场跑，不贴旧截图。
> 角色代号：A 图谱 / B 感知 / C 编排 / D 评测 / E 部署 / F 集成（D、F 同一人）。

## 1. 前置（2 分钟）

```bash
# 1) Neo4j 在跑（本机或容器都行）
docker ps --filter name=neo4j

# 2) 依赖已装
python -m pip install -r requirements.txt

# 3) 确认 .env 指向当前库
grep NEO4J_URI .env
```

> 空库也能直接跑：脚本会先检测节点数，为 0 时自动执行一次 `init_graph.py --reset` 再演示。
> 旧版本没有这个保护，空库会在第①段报 0 行——遇到就直接先跑一次 `init_graph.py --reset`。

若容器没起：

```bash
docker run -d --name neo4j-zmt -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/[REDACTED_LOCAL_CREDENTIAL] neo4j:5.26-community
```

## 2. 一条命令跑完三条演示（3 分钟）

```bash
python eval/a2_acceptance_demo.py
```

预期输出（10 项全 PASS，节选）：

```
PASS  q_rule_1.cypher 返回四字段 / 不变量        hops=3 path=[Product:P001, Category:C_MOBILE, Rule:R1, Window:W_R1]
PASS  q_rule_2.cypher 返回四字段 / 不变量        hops=4 ... Standard:S_R1_crack
PASS  q_rule_3.cypher 返回四字段 / 不变量        rows=4
PASS  P999 在 Cypher 层返回 0 行、不抛异常
PASS  P999 节点层返回空数组 + error=E02，不崩、不 500
PASS  第 1 次 --reset：38 节点 / 33 关系 / 孤立 0 / 订单 10 / 外键 0 悬空
PASS  第 2 次 --reset：计数与第 1 次完全一致（幂等）
PASS  verify_week2.py 逐项校验 16/16 PASS
PASS  sample query 返回 top-5，每条带 rule_id/chunk_id/score
PASS  tasks.json 20 条同批跑出 top-5（16 条有规则，hit@5 ≥ 12）
共 10 项，通过 10，失败 0 → PASS
```

日志写到 `docs/a2_acceptance_demo_<时间戳>.log`。

## 3. 分别看三个点（各 1 分钟）

### 3.1 A2-1 检索节点：四字段 + E02

```bash
python graph/retrieval.py --product-id P001 --damage-types 裂痕 --signed-days 3   # 4 跳 + S_R1_crack
python graph/retrieval.py --product-id P001 --damage-types 裂痕 --signed-days 9   # 窗口外 → 3 跳
python graph/retrieval.py --product-id P003 --damage-types 裂痕                   # R2 未定义该标准 → 3 跳 + evidence=null
python graph/retrieval.py --product-id P999 --damage-types 裂痕                   # E02，退出码仍 0
python graph/retrieval.py --self-test                                             # 10/10
```

### 3.2 A2-2 订单 10 笔 + A2-3 完整性

```bash
python graph/seed/check_seed.py
# 10 项 PASS；末尾打印窗口覆盖摘要：R1 6/7/9 天、R2 13/15/20 天、R3 3/4/8 天

python graph/init_graph.py --reset
# 38 节点 / 33 关系 / 孤立 0 / 订单 10 / 缺时区 pay_time 0 / 规则覆盖 3/3

python graph/verify_week2.py
# 16/16 PASS
```

### 3.3 A2-4 基线

```bash
python graph/baseline/build_index.py     # 7 个 chunk（R1 4 / R2 1 / R3 2）
python graph/baseline/run_tasks.py       # hit@1 9/16、hit@5 12/16、MRR 0.6187
python graph/baseline/query.py --query "手机屏幕裂了能退吗" --top-k 5
```

## 4. 数字怎么解释（必看）

### 4.1 为什么是 38 / 33，不是清单上的 33/28 或 40/35？

| 数字 | 口径 | 出处 |
| --- | --- | --- |
| 33 / 28 | 9 条标准 + 3 笔订单 | 第 1 周 |
| 40 / 35 | 9 条标准 + 10 笔订单 | 第 2 周中期 |
| **38 / 33** | **7 条标准 + 10 笔订单**（结构 28 + N；关系 23 + N） | 按 D2-1 标注对齐后 |

`docker-compose` 与 `verify_week2.py` 都按 38 / 33 断言，现场复跑即可自证。

### 4.2 为什么标准从 9 条变成 7 条？

D2-1 标注里，家电（R2）的裂痕/包装破损/缺件/污渍样本 `gold_hops` 都是 3，说明这些类型**不需要标准节点**（规则结论本身就是"需人工"）。所以 R2 只保留"无明显破损"一条；R1 补了污渍（t_005 需要）、R3 补了缺件（t_014 需要），最终 4+1+2=7 条。

### 4.3 路径核验为什么从 9/20 变成 20/20？

中期标注与 seed 是两套目录（P003/P004 空调洗衣机 vs 笔记本平板、`C_APPAREL` vs `C_CLOTHING`、`S_R1_pkg` vs `S_R1_package`）。按组长要求"以标注为准"调整 seed 后重跑：

```bash
python eval/path_check.py        # 20/20，hops 分布 4:8 / 3:8 / 0:4 与 gold 一致
```

## 5. 常见追问（现场答）

| 追问 | 答 |
| --- | --- |
| 为什么是 38/33？ | 7 条标准 + 10 笔订单：结构 28（10+5+3+3+7）+ 10 订单；关系 23（10+3+3+7）+ 10 笔 RefersTo。清单上的 33/28 与 40/35 都是旧口径。 |
| 20 条只过 9 条，是不是图谱错了？ | 那是中期结论。按标注对齐 seed 后是 **20/20**；对齐内容见 `docs/selfcheck_yanghaobo.md` §1.2。 |
| 窗口外怎么裁？ | `q_window.cypher` 返回 `outside_window_decision = 不可退换`（D2-2 定稿，与 t_004/t_015 一致），C 直接取，不硬编码；A 只回 3 跳路径。 |
| 标准未覆盖算 E02 吗？ | 不算。E02 是"没有规则"；标准未覆盖是"规则有这个商品，但破损类型不在条款里"，返回 3 跳 + `rule_evidence=null`，由 `decide` 转人工。 |
| 基线为什么只有 7 个 chunk、指标还下降了？ | 一条标准一个 chunk；R2 只剩 1 条标准，家电类 query 没有可召回的块。这是数据口径，不是实现退化，第 3 周对照实验两组共用同一批数据。 |
| 容器里为什么连不上 localhost？ | 容器内走服务名 `bolt://neo4j:7687`；compose 的 init 服务用 `environment` 覆盖。 |
| `.env` 为什么在仓库里？ | 团队约定：队友 clone 即可跑，是演示口令不是生产凭据；详见 `Q&A.md` Q2。 |
| 能重复跑吗？ | `--reset` 幂等，两次 38/33；`init_graph.py` 只删本项目 6 类标签。 |

## 6. 证据位置

| 内容 | 文件 |
| --- | --- |
| 一键演示日志 | `docs/a2_acceptance_demo_<时间戳>.log` |
| 建图报告 | `docs/graph_report.md` |
| 16 项校验 JSON | `docs/verify_week2.json` |
| 路径核验 20 条 | `eval/path_check.md` / `.csv` / `.json` |
| 基线结果 | `eval/vector_baseline_top5.jsonl`、`eval/vector_baseline_summary.json` |
| 容器内执行 | `docs/container_report.md`（历史 40/35）、`docs/container_compose_run_20261206.log` |
| 当周截图 | `docs/screenshots/*_20261206.png`（w2 中期口径，见该目录 README） |
