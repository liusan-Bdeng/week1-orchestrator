#!/usr/bin/env python3
"""A2-3 图谱完整性机器校验：把报告里的数字逐项变成 PASS/FAIL。

校验项：
1) 6 类节点逐项计数 = 种子行数（Product 10 / Category 5 / Rule 3 / Window 3 / Standard 7 / Order 10）；
2) 节点合计 = 28 + N，关系合计 = 23 + N（N=订单数；结构节点含 7 条标准）；
3) 孤立节点 = 0；
4) 3 条规则的窗口与标准覆盖率 = 3/3；
5) 订单 → 商品外键 0 悬空，pay_time 全部含时区；
6) 3 个唯一约束 + 2 个检索索引齐备；
7) 同一会话连查两次，计数完全一致（幂等读）。

用法：
    python graph/verify_week2.py
    python graph/verify_week2.py --json docs/verify_week2.json
退出码：0 全 PASS；1 有 FAIL；2 连接失败。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_ENV = ROOT.parent / ".env"
EXPECTED_NODES = {"Product": 10, "Category": 5, "Rule": 3, "Window": 3, "Standard": 7, "Order": 10}
EXPECTED_CONSTRAINTS = {"product_id_unique", "category_id_unique", "rule_id_unique"}
EXPECTED_INDEXES = {"product_name_idx", "standard_damage_type_idx"}


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip().strip('"').strip("'")
    import os
    for key in ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE"):
        if os.getenv(key):
            values[key] = os.environ[key]
    values.setdefault("NEO4J_URI", "bolt://neo4j:7687")
    values.setdefault("NEO4J_USER", "neo4j")
    values.setdefault("NEO4J_DATABASE", "neo4j")
    return values


def collect(session) -> dict:
    counts = {
        label: session.run(f"MATCH (n:`{label}`) RETURN count(n) AS c").single()["c"]
        for label in EXPECTED_NODES
    }
    rels = {
        rel: session.run(f"MATCH ()-[r:`{rel}`]->() RETURN count(r) AS c").single()["c"]
        for rel in ("BelongsTo", "AppliesTo", "HasWindow", "HasStandard", "RefersTo")
    }
    return {
        "node_counts": counts,
        "rel_counts": rels,
        "nodes_total": session.run(
            "MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) RETURN count(n) AS c",
            labels=list(EXPECTED_NODES),
        ).single()["c"],
        "rels_total": session.run(
            "MATCH ()-[r]->() WHERE type(r) IN $types RETURN count(r) AS c",
            types=list(rels),
        ).single()["c"],
        "orphans": session.run(
            "MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) AND NOT (n)--() RETURN count(n) AS c",
            labels=list(EXPECTED_NODES),
        ).single()["c"],
        "rules_without_window": session.run(
            "MATCH (r:Rule) WHERE NOT (r)-[:HasWindow]->(:Window) RETURN collect(r.rule_id) AS ids"
        ).single()["ids"],
        "rules_without_standard": session.run(
            "MATCH (r:Rule) WHERE NOT (r)-[:HasStandard]->(:Standard) RETURN collect(r.rule_id) AS ids"
        ).single()["ids"],
        "orders_without_product": session.run(
            "MATCH (o:Order) WHERE NOT (o)-[:RefersTo]->(:Product) RETURN count(o) AS c"
        ).single()["c"],
        "orders_missing_pay_time": session.run(
            "MATCH (o:Order) WHERE o.pay_time IS NULL OR NOT o.pay_time CONTAINS '+' RETURN count(o) AS c"
        ).single()["c"],
        "constraints": sorted(
            row["name"] for row in session.run("SHOW CONSTRAINTS YIELD name")
            if row["name"] in EXPECTED_CONSTRAINTS
        ),
        "indexes": sorted(
            row["name"] for row in session.run("SHOW INDEXES YIELD name")
            if row["name"] in EXPECTED_INDEXES
        ),
    }


def evaluate(metrics: dict) -> list[tuple[str, bool, str]]:
    checks = []
    for label, expected in EXPECTED_NODES.items():
        actual = metrics["node_counts"][label]
        checks.append((f"节点 {label} = {expected}", actual == expected, f"实际 {actual}"))
    orders = metrics["node_counts"]["Order"]
    expected_nodes = 28 + orders
    expected_rels = 23 + orders
    checks.append((f"节点合计 = 28 + {orders} = {expected_nodes}",
                   metrics["nodes_total"] == expected_nodes, f"实际 {metrics['nodes_total']}"))
    checks.append((f"关系合计 = 23 + {orders} = {expected_rels}",
                   metrics["rels_total"] == expected_rels, f"实际 {metrics['rels_total']}"))
    checks.append(("孤立节点 = 0", metrics["orphans"] == 0, f"实际 {metrics['orphans']}"))
    checks.append(("3 条规则窗口覆盖 3/3", not metrics["rules_without_window"],
                   f"缺窗口 {metrics['rules_without_window']}"))
    checks.append(("3 条规则标准覆盖 3/3", not metrics["rules_without_standard"],
                   f"缺标准 {metrics['rules_without_standard']}"))
    checks.append(("订单 → 商品外键 0 悬空", metrics["orders_without_product"] == 0,
                   f"悬空 {metrics['orders_without_product']}"))
    checks.append(("订单 pay_time 全部含时区", metrics["orders_missing_pay_time"] == 0,
                   f"缺失 {metrics['orders_missing_pay_time']}"))
    checks.append(("唯一约束 3/3", len(metrics["constraints"]) == 3,
                   f"实际 {metrics['constraints']}"))
    checks.append(("检索索引 2/2", len(metrics["indexes"]) == 2,
                   f"实际 {metrics['indexes']}"))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2-3 图谱完整性机器校验（PASS/FAIL）")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV), help=".env 路径")
    parser.add_argument("--json", help="把结果另存为 JSON")
    args = parser.parse_args(argv)

    env = load_env(Path(args.env_file))
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("未安装 neo4j 驱动：pip install -r graph/requirements.txt", file=sys.stderr)
        return 2
    password = env.get("NEO4J_PASSWORD", "")
    if not password or password.startswith("change_me"):
        print("NEO4J_PASSWORD 未配置：确认仓库根目录的 .env 存在（随仓库提供演示口令）", file=sys.stderr)
        return 2
    try:
        # notifications_min_severity="OFF"：空库/半灌数时不再刷 UnknownLabel/Property 警告
        try:
            driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password),
                                            notifications_min_severity="OFF")
        except TypeError:  # 老版本驱动不认该参数
            driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
        driver.verify_connectivity()
    except Exception as exc:
        print(f"连接失败：{exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 2

    try:
        with driver.session(database=env["NEO4J_DATABASE"]) as session:
            first = collect(session)
            second = collect(session)
    finally:
        driver.close()

    deterministic = first == second
    checks = evaluate(first)
    checks.append(("同一会话连查两次计数一致", deterministic, "幂等读"))
    for index, (name, ok, detail) in enumerate(checks, start=1):
        print(f"[{index:>2}/{len(checks)}] {name:<34} {'PASS' if ok else 'FAIL'}  {detail}")
    failed = [name for name, ok, _ in checks if not ok]
    print("-" * 78)
    print(f"汇总：{len(checks) - len(failed)} 项通过，{len(failed)} 项失败 → {'PASS' if not failed else 'FAIL'}")

    if args.json:
        payload = {
            "checks": [{"name": name, "ok": ok, "detail": detail} for name, ok, detail in checks],
            "metrics": first,
            "all_pass": not failed,
        }
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入：{args.json}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
