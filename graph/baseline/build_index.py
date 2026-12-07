#!/usr/bin/env python3
"""A2-4 建库脚本：把 rules + windows + standards 拼成规则文本块并落索引文件。

输出：graph/baseline/index.json
字段：chunk_id / rule_id / damage_type / text（+ 向量与 idf，供 query 使用）
切片：一条标准一个 chunk（9 条），text 同时带规则结论与窗口天数，保证“规则+窗口+标准”完整。

用法：
    python graph/baseline/build_index.py
    python graph/baseline/build_index.py --data-dir graph/seed --out graph/baseline/index.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # pi/
SEED_DIR = ROOT / "graph" / "week2" / "seed"
INDEX_PATH = ROOT / "graph" / "baseline" / "index.json"
SLUG = {"裂痕": "crack", "污渍": "stain", "缺件": "missing", "包装破损": "pkg", "无明显破损": "none"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(handle)]


def build_chunks(data_dir: Path) -> list[dict]:
    categories = {row["category_id"]: row["name"] for row in read_csv(data_dir / "categories.csv")}
    rules = read_csv(data_dir / "rules.csv")
    windows = {row["rule_id"]: row for row in read_csv(data_dir / "windows.csv")}
    standards = read_csv(data_dir / "standards.csv")

    chunks = []
    for rule in rules:
        window = windows.get(rule["rule_id"], {})
        for standard in standards:
            if standard["rule_id"] != rule["rule_id"]:
                continue
            slug = SLUG.get(standard["damage_type"], "unknown")
            text = (
                f"规则 {rule['rule_id']} {rule['rule_name']}；"
                f"品类 {categories.get(rule['category_id'], rule['category_id'])}；"
                f"规则结论 {rule['decision']}；"
                f"时间窗口 签收后 {window.get('days', '?')} 天内（自{window.get('start_from', '签收')}起算）；"
                f"破损类型 {standard['damage_type']}；"
                f"是否非人为 {standard['is_non_human']}；"
                f"判定阈值 {standard['threshold']}。"
            )
            chunks.append(
                {
                    "chunk_id": f"chunk_{rule['rule_id']}_{slug}",
                    "rule_id": rule["rule_id"],
                    "damage_type": standard["damage_type"],
                    "text": text,
                }
            )
    return chunks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2-4 纯向量 RAG 基线建库（rules+windows+standards → chunk）")
    parser.add_argument("--data-dir", default=str(SEED_DIR), help="种子 csv 目录，默认 graph/seed")
    parser.add_argument("--out", default=str(INDEX_PATH), help="索引输出路径，默认 graph/baseline/index.json")
    args = parser.parse_args(argv)

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vector_index import VectorIndex, build  # noqa: E402

    chunks = build_chunks(Path(args.data_dir))
    if not chunks:
        print("错误：没有生成任何 chunk，请检查 seed csv", file=sys.stderr)
        return 1
    index = VectorIndex(build(chunks))
    index.save(args.out)
    print(f"已建库：{len(chunks)} 个 chunk → {args.out}")
    for chunk in chunks:
        print(f"  {chunk['chunk_id']:<24} rule={chunk['rule_id']} damage={chunk['damage_type']}")
    print(json.dumps({"chunk_count": len(chunks), "embedder": index.data["embedder"],
                      "ngram_range": index.data["ngram_range"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
