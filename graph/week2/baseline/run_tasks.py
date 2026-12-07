#!/usr/bin/env python3
"""A2-4 与 D 的 20 条 tasks.json 同批跑基线：每条 query 取 top-5，统计规则命中。

输出：
- eval/vector_baseline_top5.jsonl：每条任务一行，含 top-5、gold_rule_ids、hit@1/hit@5
- eval/vector_baseline_summary.json：汇总 hit@1 / hit@5 / MRR（仅统计 gold_path 里有 Rule 的样本）

说明：纯向量基线只能检索“规则块”，没有路径与 hops，因此只评价 rule 检索命中，
      不参与 gold_path / gold_hops 的比较；E02 样本（gold_path=[]）单列，不计入命中率。

用法：
    python graph/baseline/run_tasks.py
    python graph/baseline/run_tasks.py --tasks eval/input/tasks.json --top-k 5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TASKS = ROOT / "eval" / "input" / "tasks.json"
DEFAULT_INDEX = ROOT / "graph" / "baseline" / "index.json"
DEFAULT_JSONL = ROOT / "eval" / "vector_baseline_top5.jsonl"
DEFAULT_SUMMARY = ROOT / "eval" / "vector_baseline_summary.json"


def gold_rule_ids(task: dict) -> list[str]:
    return [
        node.split(":", 1)[1]
        for node in task.get("gold_path") or []
        if node.startswith("Rule:")
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2-4 基线批量跑 tasks.json，输出 top-5 与规则命中率")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS), help="tasks.json 路径")
    parser.add_argument("--index", default=str(DEFAULT_INDEX), help="向量索引路径")
    parser.add_argument("--top-k", type=int, default=5, help="top-k，默认 5")
    parser.add_argument("--out", default=str(DEFAULT_JSONL), help="逐条结果 jsonl")
    parser.add_argument("--summary", default=str(DEFAULT_SUMMARY), help="汇总 json")
    args = parser.parse_args(argv)

    tasks_path = Path(args.tasks)
    if not tasks_path.is_file():
        print(f"tasks.json 不存在：{tasks_path}", file=sys.stderr)
        return 1
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    if not isinstance(tasks, list) or not tasks:
        print("tasks.json 不是非空数组", file=sys.stderr)
        return 1

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vector_index import VectorIndex  # noqa: E402

    index = VectorIndex.load(args.index)
    rows = []
    hit1 = hit5 = 0
    reciprocal_rank = 0.0
    with_rule = 0
    e02 = 0
    for task in tasks:
        gold_rules = gold_rule_ids(task)
        top = index.search(task["query"], top_k=args.top_k)
        ranks = [item["rank"] for item in top if item["rule_id"] in gold_rules]
        first = min(ranks) if ranks else None
        is_e02 = not gold_rules
        if is_e02:
            e02 += 1
        else:
            with_rule += 1
            if first == 1:
                hit1 += 1
            if first is not None and first <= args.top_k:
                hit5 += 1
                reciprocal_rank += 1.0 / first
        rows.append(
            {
                "task_id": task["task_id"],
                "query": task["query"],
                "gold_answer": task.get("gold_answer"),
                "gold_rule_ids": gold_rules,
                "is_e02": is_e02,
                "hit_at_1": first == 1,
                "hit_at_5": bool(first and first <= args.top_k),
                "first_hit_rank": first,
                "top_k": top,
            }
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "index_version": index.data["version"],
        "embedder": index.data["embedder"],
        "top_k": args.top_k,
        "task_total": len(tasks),
        "task_with_rule": with_rule,
        "task_e02": e02,
        "hit_at_1": hit1,
        "hit_at_5": hit5,
        "hit_at_1_rate": round(hit1 / with_rule, 4) if with_rule else None,
        "hit_at_5_rate": round(hit5 / with_rule, 4) if with_rule else None,
        "mrr": round(reciprocal_rank / with_rule, 4) if with_rule else None,
        "note": "仅统计 gold_path 含 Rule 的样本；E02 样本 gold_path=[]，只单列不计入命中率。",
    }
    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n逐条结果：{out_path}\n汇总：{summary_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
