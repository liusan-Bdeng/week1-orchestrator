#!/usr/bin/env python3
"""A2-4 查询入口：任给一条 query 返回 top-k 规则块（含 score / rule_id）。

用法：
    python graph/baseline/query.py --query "手机屏幕有裂痕，签收 3 天，能退换吗"
    python graph/baseline/query.py --query "卫衣上有大片油渍" --top-k 3

输出 JSON：
{
  "query": "...",
  "top_k": 5,
  "index_version": "a2-4/1.0",
  "embedder": "char-ngram-tfidf",
  "results": [
    {"rank": 1, "chunk_id": "chunk_R1_crack", "rule_id": "R1",
     "damage_type": "裂痕", "score": 0.42, "text": "规则 R1 ..."}
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX_PATH = ROOT / "graph" / "baseline" / "index.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2-4 纯向量 RAG 基线查询入口")
    parser.add_argument("--query", required=True, help="用户诉求文本")
    parser.add_argument("--top-k", type=int, default=5, help="返回条数，默认 5")
    parser.add_argument("--index", default=str(INDEX_PATH), help="索引文件，默认 graph/baseline/index.json")
    parser.add_argument("--text", action="store_true", help="在结果里保留完整 chunk 文本（默认保留）")
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k 必须 >= 1")

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vector_index import VectorIndex  # noqa: E402

    path = Path(args.index)
    if not path.is_file():
        print(f"索引不存在：{path}\n先运行 python graph/baseline/build_index.py", file=sys.stderr)
        return 2
    index = VectorIndex.load(path)
    payload = {
        "query": args.query,
        "top_k": args.top_k,
        "index_version": index.data["version"],
        "embedder": index.data["embedder"],
        "results": index.search(args.query, top_k=args.top_k),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
