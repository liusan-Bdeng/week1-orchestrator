# A2-4 纯向量 RAG 基线库（第 3 周对照组的唯一检索层）

> 目标：把 `rules + windows + standards` 拼成规则文本块入向量库，任给一条 query 返回 top-k，
> 字段固定 `chunk_id / rule_id / text / damage_type + score`；第 3 周对照实验直接调用，不需二次改造。

## 1. 交付文件

| 文件 | 作用 |
| --- | --- |
| `graph/baseline/build_index.py` | 读 3 张 csv，拼 9 个规则块，建索引并落盘 |
| `graph/baseline/index.json` | 索引文件：chunk 文本 + 向量 + idf |
| `graph/baseline/query.py` | 查询入口：任给 query 返回 top-k JSON |
| `graph/baseline/vector_index.py` | 向量化 / 建库 / 检索实现（纯标准库） |
| `graph/baseline/run_tasks.py` | 与 `eval/input/tasks.json` 同批跑 20 条，输出命中率 |
| `eval/vector_baseline_top5.jsonl` | 20 条逐条 top-5 结果 |
| `eval/vector_baseline_summary.json` | 汇总 hit@1 / hit@5 / MRR |

## 2. 切片口径

一条 Standard 一个 chunk（共 7 条：R1 4 + R2 1 + R3 2），chunk 文本同时包含规则、窗口、标准：

```
规则 R1 手机非人为破损退换；品类 手机数码；规则结论 可退换；
时间窗口 签收后 7 天内（自签收起算）；破损类型 裂痕；
是否非人为 true；判定阈值 长度≥5mm 或影响显示。
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `chunk_id` | string | `chunk_<rule_id>_<slug>`，如 `chunk_R1_crack` |
| `rule_id` | string | `R1` / `R2` / `R3` |
| `damage_type` | string | 5 值枚举之一 |
| `text` | string | 规则 + 窗口 + 标准原文 |
| `score` | float | 查询时返回，余弦相似度 0~1 |

## 3. 向量化方案（为什么不是 sentence-transformers）

- 交付环境为 `python:3.11.9-slim`，第 2 周不保证容器内能联网下载 embedding 模型；
  基线要求“第 3 周直接调用”，因此先用**零依赖**的字符 n-gram TF-IDF + 余弦相似度占位。
- 中文按字符 1~3 gram，英文/数字按词；sublinear tf + idf + L2 归一化。
- 查询前去掉订单号 `O2026...` 与括号补充，避免数字噪声主导得分。
- 第 3 周若换真实 embedding：只替换 `vector_index.py` 的 `build / _query_vector`，
  调用方仍用 `VectorIndex.load(...).search(query, top_k=5)`，字段与输出格式不变。

## 4. 命令

```bash
cd ~/test/zmt/work/work2/pi

# 建库（9 个 chunk）
python graph/baseline/build_index.py

# 任给一条 query → top-5
python graph/baseline/query.py --query "手机屏幕有明显裂痕，签收 3 天，能退换吗" --top-k 5

# 与 tasks.json 同批跑 20 条
python graph/baseline/run_tasks.py
```

查询输出：

```json
{
  "query": "手机屏幕有明显裂痕，签收 3 天，能退换吗",
  "top_k": 5,
  "index_version": "a2-4/1.0",
  "embedder": "char-ngram-tfidf",
  "results": [
    {"rank": 1, "chunk_id": "chunk_R1_crack", "rule_id": "R1",
     "damage_type": "裂痕", "score": 0.374246, "text": "规则 R1 ..."}
  ]
}
```

## 5. 与 tasks.json 同批结果（2026-12-06）

| 指标 | 值 |
| --- | --- |
| 任务总数 | 20 |
| 有规则样本（gold_path 含 Rule） | 16 |
| E02 样本（gold_path=[]） | 4（单列，不计入命中率） |
| hit@1 | **9 / 16 = 56.25%** |
| hit@5 | **12 / 16 = 75%** |
| MRR | **0.6187** |

说明：

- 只评价“规则块检索命中”，纯向量基线没有路径与 hops，不参与 `gold_path / gold_hops` 比较。
- 未命中/排序靠后的样本主要是 query 里没有品类词（如 t_011“内筒有明显污渍”没有“洗衣机”），
  词面向量把“污渍”匹配到 R3；这正是第 3 周对照实验要观察的“无路径/只靠文本相似”的弱点。
- 对齐 D2-1 后指标由 10/15 降到 9/12：R2 只剩 1 条标准（家电其它类型按标注就不该有标准节点），
  家电类 query 在基线里没有可用 chunk 可召回。这是**数据口径**导致的，不是实现退化；
  第 3 周对照实验应把这一点写进"同条件"说明（GraphRAG 组同样只有 7 条标准）。
- 索引版本 `a2-4/1.0`，embedder `char-ngram-tfidf`，第 3 周换 embedding 时版本号升级、旧结果留档。

## 6. 第 3 周直接调用

```python
from graph.baseline.vector_index import VectorIndex

index = VectorIndex.load("graph/baseline/index.json")
hits = index.search("空调外壳有裂痕，签收 10 天", top_k=5)
for hit in hits:
    print(hit["rank"], hit["rule_id"], hit["damage_type"], hit["score"])
```

或者命令行：

```bash
python graph/baseline/query.py --query "空调外壳有裂痕，签收 10 天" --top-k 5
```

## 7. 已知限制（写进第 3 周对照实验的“同条件”说明）

1. 词面匹配对同义改写不敏感（“裂了”/“裂纹”/“碎屏”），真实 embedding 会更稳。
2. 无法表达“窗口外 / 标准未覆盖”这类结构条件；它只返回 top-k 规则块，不返回路径。
3. 9 个 chunk 的语料极小，hit@1 的方差大；结论只对同批 20 条样本成立。
4. 基线不含“订单事实”和“裁决”，第 3 周对照实验只比较检索层，不比较端到端答案。
