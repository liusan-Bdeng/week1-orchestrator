"""A2-4 纯向量 RAG 基线：字符 n-gram TF-IDF + 余弦相似度（零第三方依赖）。

为什么不用 sentence-transformers：
- 第 2 周交付环境锁 Python 3.11.9-slim，不保证能联网下载模型；基线要求“第 3 周直接调用，
  不需二次改造”，因此先用可复现、无外部服务的向量空间基线占位。
- 接口按 `chunk_id / rule_id / text / damage_type + score` 固定；第 3 周若换 embedding，
  只需替换 `build/query` 里的向量化，不必改调用方。

纯 Python 实现，字符 1~3 gram，sublinear tf + idf + L2 归一化，余弦相似度。
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

NGRAM_RANGE = (1, 3)
INDEX_VERSION = "a2-4/1.0"
EMBEDDER = "char-ngram-tfidf"

CJK = r"\u4e00-\u9fff"
TOKEN_RE = re.compile(f"[{CJK}]+|[a-z0-9]+")


def normalize(text: str) -> str:
    """清洗 query / chunk：去订单号与括号补充，保留中文、字母、数字。

    订单号（O2026...）与标点对规则检索是噪声；去掉后基线不靠“订单号碰巧相同”得分。
    """
    text = re.sub(r"[（(][^）)]*[）)]", " ", text or "")
    text = re.sub(r"\bO\d{6,}\b", " ", text, flags=re.IGNORECASE)
    text = text.lower()
    return " ".join(TOKEN_RE.findall(text))


def tokenize(text: str) -> list[str]:
    """中文按字符 1~3 gram，英文/数字按词；返回可重复 token 列表（保留词频）。"""
    tokens: list[str] = []
    for match in TOKEN_RE.finditer(normalize(text)):
        piece = match.group(0)
        if piece[0].isascii():
            tokens.append(piece)
            continue
        chars = list(piece)
        for n in range(NGRAM_RANGE[0], NGRAM_RANGE[1] + 1):
            tokens.extend("".join(chars[i:i + n]) for i in range(len(chars) - n + 1))
    return tokens


def term_frequencies(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for token in tokenize(text):
        counts[token] = counts.get(token, 0) + 1
    return counts


def build(chunks: list[dict]) -> dict:
    """chunks: [{chunk_id, rule_id, damage_type, text}] → 可落盘的索引字典。"""
    doc_freq: dict[str, int] = {}
    tf_list = []
    for chunk in chunks:
        tf = term_frequencies(chunk["text"])
        tf_list.append(tf)
        for term in tf:
            doc_freq[term] = doc_freq.get(term, 0) + 1
    total = len(chunks)
    idf = {term: math.log((total + 1) / (df + 1)) + 1.0 for term, df in doc_freq.items()}

    docs = []
    for chunk, tf in zip(chunks, tf_list):
        vector = {}
        for term, count in tf.items():
            vector[term] = (1.0 + math.log(count)) * idf[term]
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        docs.append(
            {
                "chunk_id": chunk["chunk_id"],
                "rule_id": chunk["rule_id"],
                "damage_type": chunk["damage_type"],
                "text": chunk["text"],
                "vector": {term: round(value / norm, 6) for term, value in sorted(vector.items())},
            }
        )
    return {
        "version": INDEX_VERSION,
        "embedder": EMBEDDER,
        "ngram_range": list(NGRAM_RANGE),
        "chunk_count": len(docs),
        "idf": {term: round(value, 6) for term, value in sorted(idf.items())},
        "chunks": docs,
    }


def _query_vector(text: str, idf: dict[str, float]) -> dict[str, float]:
    tf = term_frequencies(text)
    vector = {
        term: (1.0 + math.log(count)) * idf[term]
        for term, count in tf.items()
        if term in idf
    }
    norm = math.sqrt(sum(value * value for value in vector.values()))
    if not norm:
        return {}
    return {term: value / norm for term, value in vector.items()}


class VectorIndex:
    def __init__(self, data: dict):
        self.data = data
        self.chunks = data["chunks"]
        self.idf = data["idf"]

    @classmethod
    def load(cls, path: str | Path) -> "VectorIndex":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """返回 top-k：rank / chunk_id / rule_id / damage_type / score / text。"""
        query_vector = _query_vector(query, self.idf)
        if not query_vector:
            return []
        scored = []
        for chunk in self.chunks:
            score = sum(weight * chunk["vector"].get(term, 0.0) for term, weight in query_vector.items())
            scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1]["chunk_id"]))
        results = []
        for rank, (score, chunk) in enumerate(scored[:top_k], start=1):
            results.append(
                {
                    "rank": rank,
                    "chunk_id": chunk["chunk_id"],
                    "rule_id": chunk["rule_id"],
                    "damage_type": chunk["damage_type"],
                    "score": round(score, 6),
                    "text": chunk["text"],
                }
            )
        return results
