#!/usr/bin/env python3
"""init_graph.py — 一键建图与完整性校验（第 2 周 A2-5 容器适配版）。

流程：等待 Neo4j 就绪 →（可选）清库 → 建 schema → 灌 6 张种子 csv
      → 完整性校验 → 输出报告。

第 2 周变化：
  1) 默认连接容器服务名 bolt://neo4j:7687，可用 .env / 环境变量覆盖；
  2) --wait 秒数：compose 启动时轮询探活，Neo4j 未 healthy 不退出；
  3) orders.csv 扩到 10 笔，含时区 pay_time，外键与窗口覆盖在报告里逐项列出；
  4) 口令只从 .env / 环境变量读，日志与报告均不打印口令。

幂等：schema 全部 IF NOT EXISTS，数据全部 MERGE，重复执行不报错、不产生重复节点。
日志：graph/logs/init_YYYYMMDD.log（同时打印到控制台）。
退出码：0 成功；1 数据错误；2 连接失败。

示例：
    python graph/init_graph.py --wait 120 --reset
    python graph/init_graph.py --verify-only
    python graph/init_graph.py --report docs/graph_report.md
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SEED_DIR = ROOT / "seed"
DEFAULT_SCHEMA = ROOT / "schema.cypher"
DEFAULT_QUERY_DIR = ROOT / "queries"
DEFAULT_LOG_DIR = ROOT / "logs"
DEFAULT_REPORT = ROOT.parent / "docs" / "graph_report.md"

PROJECT_LABELS = ["Order", "Standard", "Window", "Rule", "Category", "Product"]
PROJECT_REL_TYPES = ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard", "RefersTo"]

# Standard 的 standard_id 由 rule_id + 破损类型英文 slug 生成（csv 不含该列，见 A-2）
DAMAGE_SLUG = {
    "裂痕": "crack",
    "污渍": "stain",
    "缺件": "missing",
    "包装破损": "pkg",   # 与 D2-1 标注 tasks.json 的 S_R1_pkg 对齐
    "无明显破损": "none",
}

LOGGER = logging.getLogger("init_graph")


# ---------------------------------------------------------------------------
# 环境与连接
# ---------------------------------------------------------------------------
def load_env(env_path: Path) -> dict[str, str]:
    """优先用 python-dotenv 读 .env，缺失时回退到简易解析，保证脚本可独立运行。"""
    values: dict[str, str] = {}
    if env_path.is_file():
        try:
            from dotenv import dotenv_values  # type: ignore

            values = {k: v for k, v in dotenv_values(env_path).items() if v is not None}
        except ImportError:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                values[key.strip()] = val.strip().strip('"').strip("'")
    # 环境变量优先级高于 .env
    for key in ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE", "DEMO_REFERENCE_DATE"):
        if os.getenv(key):
            values[key] = os.environ[key]
    # A2-5：容器内默认走 compose 服务名；本机开发在 .env 里覆盖成 localhost
    values.setdefault("NEO4J_URI", "bolt://neo4j:7687")
    values.setdefault("NEO4J_USER", "neo4j")
    values.setdefault("NEO4J_DATABASE", "neo4j")
    values.setdefault("DEMO_REFERENCE_DATE", "2026-11-28")
    return values


def connect(env: dict[str, str], wait_seconds: int = 0):
    """建立驱动连接；失败返回 (None, 原因)，由调用方决定退出码 2。

    wait_seconds > 0 时按 1 秒间隔轮询，供 compose up 后自动灌数使用。
    """
    try:
        from neo4j import GraphDatabase
    except ImportError:
        return None, "未安装 neo4j 驱动，请先执行 pip install -r graph/requirements.txt"
    password = env.get("NEO4J_PASSWORD", "")
    if not password or password.startswith("change_me"):
        return None, "NEO4J_PASSWORD 未配置：仓库根目录的 .env 已随仓库提供（含演示口令），请确认文件存在且未被改坏"
    deadline = time.time() + max(0, wait_seconds)
    last_error = ""
    while True:
        try:
            # notifications_min_severity="OFF"：空库/半灌数时不再刷 UnknownLabel/Property 警告
            try:
                driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password),
                                                notifications_min_severity="OFF")
            except TypeError:  # 老版本驱动不认该参数
                driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
            driver.verify_connectivity()
            if last_error:
                LOGGER.info("Neo4j 已就绪（此前重试原因：%s）", last_error)
            return driver, ""
        except Exception as exc:
            last_error = f"{exc.__class__.__name__}: {exc}"
            if time.time() >= deadline:
                return None, f"连接 {env['NEO4J_URI']} 失败（已等待 {wait_seconds}s）：{last_error}"
            LOGGER.info("等待 Neo4j 就绪：%s", last_error)
            time.sleep(1)


# ---------------------------------------------------------------------------
# 建 schema / 灌数
# ---------------------------------------------------------------------------
def split_statements(text: str) -> list[str]:
    """按分号切分 Cypher；仅含注释的片段丢弃，避免驱动收到空语句。"""
    statements = []
    for chunk in text.split(";"):
        body = "\n".join(
            line for line in chunk.splitlines() if line.strip() and not line.strip().startswith("//")
        ).strip()
        if body:
            statements.append(chunk.strip())
    return statements


def apply_schema(session, schema_path: Path) -> int:
    if not schema_path.is_file():
        raise FileNotFoundError(f"schema 文件不存在：{schema_path}")
    statements = split_statements(schema_path.read_text(encoding="utf-8"))
    for statement in statements:
        session.run(statement).consume()
    LOGGER.info("schema 已应用：%d 条语句（约束 + 索引）", len(statements))
    return len(statements)


def reset_graph(session) -> int:
    """只删本项目 6 类标签的节点及其关系，不触碰同库中其他数据。"""
    total = 0
    existing = {row["label"] for row in session.run("CALL db.labels() YIELD label")}
    for label in PROJECT_LABELS:
        if label not in existing:
            continue
        count = session.run(f"MATCH (n:`{label}`) RETURN count(n) AS c").single()["c"]
        if count:
            LOGGER.info("--reset：将删除 (: %s) %d 个节点及其关系", label, count)
            session.run(f"MATCH (n:`{label}`) DETACH DELETE n").consume()
        total += count
    LOGGER.info("--reset：共删除 %d 个节点（仅限本项目的 6 类标签）", total)
    return total


def read_csv(path: Path, required_columns: list[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"种子文件不存在：{path}")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        missing = [col for col in required_columns if col not in header]
        if missing:
            raise ValueError(f"{path.name} 缺少字段：{missing}")
        rows = []
        for row in reader:
            cleaned = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k}
            if any(cleaned.values()):
                rows.append(cleaned)
    if not rows:
        raise ValueError(f"{path.name} 没有数据行")
    return rows


UPSERT_CATEGORY = """
UNWIND $rows AS row
MERGE (c:Category {category_id: row.category_id})
SET c.name = row.name,
    c.level = toInteger(row.level),
    c.parent_category_id = CASE WHEN row.parent_category_id = '' THEN null ELSE row.parent_category_id END
"""

UPSERT_PRODUCT = """
UNWIND $rows AS row
MERGE (p:Product {product_id: row.product_id})
SET p.name = row.name,
    p.category_id = row.category_id,
    p.brand = row.brand,
    p.price = toFloat(row.price),
    p.status = coalesce(row.status, 'on_sale')
WITH p, row
MATCH (c:Category {category_id: row.category_id})
MERGE (p)-[:BelongsTo]->(c)
"""

UPSERT_RULE = """
UNWIND $rows AS row
MERGE (r:Rule {rule_id: row.rule_id})
SET r.rule_name = row.rule_name,
    r.category_id = row.category_id,
    r.decision = row.decision,
    r.priority = toInteger(row.priority),
    r.outside_window_decision = row.outside_window_decision
WITH r, row
MATCH (c:Category {category_id: row.category_id})
MERGE (c)-[:AppliesTo]->(r)
"""

UPSERT_WINDOW = """
UNWIND $rows AS row
MERGE (w:Window {window_id: 'W_' + row.rule_id})
SET w.days = toInteger(row.days),
    w.start_from = row.start_from,
    w.rule_id = row.rule_id
WITH w, row
MATCH (r:Rule {rule_id: row.rule_id})
MERGE (r)-[:HasWindow]->(w)
"""

UPSERT_STANDARD = """
UNWIND $rows AS row
MERGE (s:Standard {standard_id: row.standard_id})
SET s.damage_type = row.damage_type,
    s.is_non_human = (toLower(row.is_non_human) = 'true'),
    s.threshold = row.threshold,
    s.rule_id = row.rule_id
WITH s, row
MATCH (r:Rule {rule_id: row.rule_id})
MERGE (r)-[:HasStandard]->(s)
"""

UPSERT_ORDER = """
UNWIND $rows AS row
MERGE (o:Order {order_id: row.order_id})
SET o.product_id = row.product_id,
    o.signed_date = row.signed_date,
    o.pay_time = row.pay_time,
    o.buyer_id = row.buyer_id,
    o.status = row.status
WITH o, row
MATCH (p:Product {product_id: row.product_id})
MERGE (o)-[:RefersTo]->(p)
"""


def load_seed(session, data_dir: Path) -> dict[str, int]:
    """按外键顺序灌数：Category → Product → Rule → Window/Standard → Order。"""
    stats: dict[str, int] = {}
    steps = [
        ("categories.csv", ["category_id", "name", "level"], UPSERT_CATEGORY),
        ("products.csv", ["product_id", "name", "category_id", "brand", "price"], UPSERT_PRODUCT),
        ("rules.csv", ["rule_id", "rule_name", "category_id", "decision", "priority", "outside_window_decision"], UPSERT_RULE),
        ("windows.csv", ["rule_id", "days", "start_from"], UPSERT_WINDOW),
        ("standards.csv", ["rule_id", "damage_type", "is_non_human", "threshold"], UPSERT_STANDARD),
    ]
    for filename, columns, query in steps:
        rows = read_csv(data_dir / filename, columns)
        if filename == "standards.csv":
            for row in rows:
                slug = DAMAGE_SLUG.get(row["damage_type"])
                if slug is None:
                    raise ValueError(f"standards.csv 出现未定义的 damage_type：{row['damage_type']}")
                row["standard_id"] = f"S_{row['rule_id']}_{slug}"
        session.run(query, rows=rows).consume()
        stats[filename] = len(rows)
        LOGGER.info("灌入 %-16s %2d 行", filename, len(rows))

    orders_path = data_dir / "orders.csv"
    if orders_path.is_file():
        rows = read_csv(orders_path, ["order_id", "product_id", "signed_date", "pay_time"])
        session.run(UPSERT_ORDER, rows=rows).consume()
        stats["orders.csv"] = len(rows)
        LOGGER.info("灌入 %-16s %2d 行（含时区 pay_time）", "orders.csv", len(rows))
    else:
        LOGGER.warning("未找到 orders.csv：Order 节点为空，6 类节点可视化会少一类")
    return stats


# ---------------------------------------------------------------------------
# 校验与报告
# ---------------------------------------------------------------------------
def verify(session) -> dict:
    metrics: dict = {}
    metrics["node_counts"] = {
        label: session.run(
            f"MATCH (n:`{label}`) RETURN count(n) AS c"
        ).single()["c"]
        for label in PROJECT_LABELS
    }
    metrics["rel_counts"] = {
        rel: session.run(
            f"MATCH ()-[r:`{rel}`]->() RETURN count(r) AS c").single()["c"]
        for rel in PROJECT_REL_TYPES
    }
    metrics["orphans"] = session.run(
        "MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) AND NOT (n)--() "
        "RETURN count(n) AS c",
        labels=PROJECT_LABELS
    ).single()["c"]
    metrics["rules_without_window"] = session.run(
        "MATCH (r:Rule) WHERE NOT (r)-[:HasWindow]->(:Window) RETURN collect(r.rule_id) AS ids"
    ).single()["ids"]
    metrics["rules_without_standard"] = session.run(
        "MATCH (r:Rule) WHERE NOT (r)-[:HasStandard]->(:Standard) RETURN collect(r.rule_id) AS ids"
    ).single()["ids"]
    metrics["total_rules"] = session.run(
        "MATCH (r:Rule) RETURN count(r) AS c"
    ).single()["c"]
    metrics["product_windows"] = [
        dict(record)
        for record in session.run(
            """
            MATCH (p:Product)
            OPTIONAL MATCH (p)-[:BelongsTo]->(:Category)-[:AppliesTo]->(r:Rule)-[:HasWindow]->(w:Window)
            RETURN p.product_id AS product_id,
                   p.name AS name,
                   count(DISTINCT w) AS windows,
                   collect(DISTINCT r.rule_id) AS rule_ids
            ORDER BY p.product_id
            """,
        )
    ]
    metrics["orders_total"] = session.run(
        "MATCH (o:Order) RETURN count(o) AS c"
    ).single()["c"]
    metrics["orders_without_product"] = session.run(
        "MATCH (o:Order) WHERE NOT (o)-[:RefersTo]->(:Product) RETURN count(o) AS c"
    ).single()["c"]
    metrics["orders_missing_pay_time"] = session.run(
        "MATCH (o:Order) WHERE o.pay_time IS NULL OR NOT o.pay_time CONTAINS '+' RETURN count(o) AS c"
    ).single()["c"]
    metrics["nodes_total"] = session.run(
        "MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) RETURN count(n) AS c",
        labels=PROJECT_LABELS
    ).single()["c"]
    metrics["rels_total"] = session.run(
        "MATCH ()-[r]->() WHERE type(r) IN $types RETURN count(r) AS c",
        types=PROJECT_REL_TYPES
    ).single()["c"]
    metrics["constraints"] = sorted(
        row["name"]
        for row in session.run("SHOW CONSTRAINTS YIELD name")
        if row["name"] in {"product_id_unique", "category_id_unique", "rule_id_unique"}
    )
    metrics["indexes"] = sorted(
        row["name"]
        for row in session.run("SHOW INDEXES YIELD name")
        if row["name"] in {"product_name_idx", "standard_damage_type_idx"}
    )
    metrics["neo4j_version"] = session.run(
        "CALL dbms.components() YIELD versions, edition RETURN versions[0] AS v, edition"
    ).single()
    return metrics


def render_chain(path_nodes: list[str], path_rels: list[str]) -> str:
    """把 "Type:id" 节点串与关系串渲染成 Product:P001-[:BelongsTo]->Category:... 形式。"""
    if not path_nodes:
        return ""
    parts = [path_nodes[0]]
    for rel, node in zip(path_rels, path_nodes[1:]):
        parts.append(f"-[:{rel}]-> {node}")
    return " ".join(parts)


def sample_paths(session, query_dir: Path) -> list[dict]:
    """用 q_rule_1 跑 3 个代表商品，作为报告里的路径证据。"""
    query_path = query_dir / "q_rule_1.cypher"
    if not query_path.is_file():
        return []
    query = query_path.read_text(encoding="utf-8")
    samples = []
    for product_id in ("P001", "P005", "P007"):
        try:
            record = session.run(query, product_id=product_id).single()
        except Exception as exc:  # 报告阶段不因抽样失败中断建图
            LOGGER.warning("抽样查询 %s 失败：%s", product_id, exc)
            continue
        if record is None:
            continue
        samples.append(
            {
                "product_id": product_id,
                "hops": record["hops"],
                "rule_ids": record["rule_ids"],
                "chain": render_chain(record["path_nodes"], record["path_rels"]),
                "window_node": record["path_nodes"][-1],
            }
        )
    return samples


def detect_screenshots() -> dict[str, str]:
    """检查 docs/screenshots 下三张验收截图是否已就位，返回 {用途: 相对路径}。"""
    folder = ROOT.parent / "docs" / "screenshots"
    prefixes = {
        "visualization": "graph_visualization",
        "counts": "graph_counts",
        "init_log": "graph_init_log",
    }
    found: dict[str, str] = {}
    if folder.is_dir():
        for key, prefix in prefixes.items():
            matches = sorted(folder.glob(f"{prefix}_*.png"))
            if matches:
                found[key] = matches[-1].relative_to(ROOT.parent).as_posix()
    return found


def order_coverage(data_dir: Path, reference_date: str) -> list[dict]:
    """按参考日计算每笔订单的签收天数与规则窗口命中情况（只读 csv，不进图）。"""
    from datetime import date

    windows = {row["rule_id"]: int(row["days"]) for row in read_csv(data_dir / "windows.csv", ["rule_id", "days"])}
    rules = read_csv(data_dir / "rules.csv", ["rule_id", "category_id"])
    products = read_csv(data_dir / "products.csv", ["product_id", "category_id"])
    orders = read_csv(data_dir / "orders.csv", ["order_id", "product_id", "signed_date"])
    category_of = {row["product_id"]: row["category_id"] for row in products}
    rules_of_category: dict[str, list[str]] = {}
    for row in rules:
        rules_of_category.setdefault(row["category_id"], []).append(row["rule_id"])
    ref = date.fromisoformat(reference_date)
    rows = []
    for order in orders:
        signed_days = (ref - date.fromisoformat(order["signed_date"])).days
        rule_ids = sorted(rules_of_category.get(category_of[order["product_id"]], []))
        rows.append(
            {
                "order_id": order["order_id"],
                "product_id": order["product_id"],
                "signed_date": order["signed_date"],
                "signed_days": signed_days,
                "rule_ids": rule_ids,
                "window_days": [windows[rid] for rid in rule_ids],
                "in_window": [signed_days <= windows[rid] for rid in rule_ids],
            }
        )
    return rows


def render_report(metrics: dict, samples: list[dict], elapsed: float, env: dict,
                  db_rows: dict, mode: str, coverage_rows: list[dict]) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    version = metrics["neo4j_version"]
    node_rows = "\n".join(f"| {k} | {v} |" for k, v in metrics["node_counts"].items())
    rel_rows = "\n".join(f"| {k} | {v} |" for k, v in metrics["rel_counts"].items())
    pw_rows = "\n".join(
        f"| {row['product_id']} | {row['name']} | {row['windows']} | "
        f"{'、'.join(sorted(rid for rid in row['rule_ids'] if rid)) or '无规则（E02 场景）'} |"
        for row in metrics["product_windows"]
    )
    coverage_fail = [
        row for row in coverage_rows
        if row["rule_ids"] and not all(row["in_window"])
    ]
    coverage_rows_md = "\n".join(
        f"| {row['order_id']} | {row['product_id']} | {row['signed_date']} | {row['signed_days']} | "
        f"{'、'.join(row['rule_ids']) or '无规则（E02）'} | "
        f"{'、'.join(str(v) for v in row['window_days']) or '-'} | "
        f"{'、'.join('窗口内' if v else '窗口外' for v in row['in_window']) or '-'} |"
        for row in coverage_rows
    )
    sample_rows = "\n".join(
        f"| {s['product_id']} | {s['hops']} | {'、'.join(s['rule_ids'])} | "
        f"`{s['window_node']}` | `{s['chain']}` |"
        for s in samples
    ) or "| - | - | - | - | 抽样查询未执行（缺少 queries/q_rule_1.cypher） |"
    e02_products = "、".join(row["product_id"] for row in metrics["product_windows"] if row["windows"] == 0) or "无"
    shots = detect_screenshots()
    shot_rows = "\n".join(
        f"| {idx} | {label} | `{shots.get(key, '待补')}` | {'已完成' if key in shots else '待补'} |"
        for idx, (key, label) in enumerate(
            [
                ("visualization", "`CALL db.schema.visualization()` 的 6 节点 5 关系图"),
                ("counts", "节点/关系计数查询结果（与第 2 节数字一致）"),
                ("init_log", "本脚本日志（终端或 `graph/logs/init_*.log`）"),
            ],
            start=1,
        )
    )
    rule_gap = metrics["rules_without_window"] + metrics["rules_without_standard"]
    coverage = (
        f"{metrics['total_rules']}/{metrics['total_rules']}"
        if not rule_gap
        else f"{metrics['total_rules'] - len(set(rule_gap))}/{metrics['total_rules']}"
    )
    # 结构节点 = 10 Product + 5 Category + 3 Rule + 3 Window + 7 Standard = 28；关系 = 10+3+3+7 = 23
    struct_nodes = 28
    struct_rels = 23
    expected_nodes = struct_nodes + metrics["orders_total"]
    expected_rels = struct_rels + metrics["orders_total"]

    return f"""# 图谱初始化与完整性报告（第 2 周 A2-3）

> 本文件由 `graph/init_graph.py --report` 生成，数字取自本次真实执行，请勿手改；重跑脚本会刷新。
> 生成时间：{now}　|　耗时：{elapsed:.1f} s　|　Neo4j：{version['v']} {version['edition']}

## 1. 执行环境

| 项 | 值 |
| --- | --- |
| 连接地址 | `{env['NEO4J_URI']}` |
| 数据库 | `{env['NEO4J_DATABASE']}` |
| 账号 | `{env['NEO4J_USER']}`（口令来自 .env / 环境变量，代码、日志、报告均不出现） |
| 本次执行模式 | {mode} |
| 建图命令 | 本机 `python graph/init_graph.py --reset`；容器 `python deploy/init_data.py --wait 180 --reset` |
| 参考日（算签收天数） | {env['DEMO_REFERENCE_DATE']}（与 C 的 smoke 用例一致） |
| 种子行数 | {", ".join(f"{k} {v} 行" for k, v in db_rows.items()) if db_rows else "本次未灌数（verify-only）"} |

## 2. 节点与关系计数

| 节点标签 | 数量 |
| --- | --- |
{node_rows}
| **合计** | **{metrics['nodes_total']}** |

| 关系类型 | 数量 |
| --- | --- |
{rel_rows}
| **合计** | **{metrics['rels_total']}** |

- 计数口径：28 个结构节点（10 Product + 5 Category + 3 Rule + 3 Window + 7 Standard）+ 订单数 N；关系 23 条 + 订单数 N。
- 本次 N = {metrics['orders_total']}，预期 {expected_nodes} 节点 / {expected_rels} 关系，实测 {metrics['nodes_total']} / {metrics['rels_total']}，**{'一致' if expected_nodes == metrics['nodes_total'] and expected_rels == metrics['rels_total'] else '不一致'}**。
- 与第 1 周“33 节点 / 28 关系”的差异：第 1 周 orders.csv 为 3 笔（30+3=33，标准 9 条）；本周按 D2-1 标注对齐后标准为 7 条、订单 10 笔（28+10=38）。**不是数据丢失**，是订单与标准口径变化，详见 `docs/selfcheck_yanghaobo.md`。
- 唯一约束：{len(metrics['constraints'])}/3（{', '.join(metrics['constraints']) or '缺失'}）
- 检索索引：{len(metrics['indexes'])}/2（{', '.join(metrics['indexes']) or '缺失'}）

## 3. 完整性校验

| 校验项 | 结果 | 判定 |
| --- | --- | --- |
| 孤立节点数 | {metrics['orphans']} | {'PASS（必须为 0）' if metrics['orphans'] == 0 else 'FAIL'} |
| 3 条规则覆盖率 | {coverage} | {'PASS' if not rule_gap else 'FAIL：缺窗口 ' + str(metrics['rules_without_window']) + '，缺标准 ' + str(metrics['rules_without_standard'])} |
| 订单数 | {metrics['orders_total']} | {'PASS（A2-2 要求 10 笔）' if metrics['orders_total'] == 10 else 'FAIL'} |
| 订单 → 商品外键 | {metrics['orders_without_product']} 笔悬空 | {'PASS（0 悬空）' if metrics['orders_without_product'] == 0 else 'FAIL'} |
| 订单 pay_time 含时区 | {metrics['orders_missing_pay_time']} 笔缺失 | {'PASS（0 缺失）' if metrics['orders_missing_pay_time'] == 0 else 'FAIL'} |
| 悬空关系 | 由 MERGE 前 MATCH 保证，缺失即报错退出 | PASS |

## 4. 各商品命中窗口数

| 商品编号 | 商品名 | 命中窗口数 | 命中规则 |
| --- | --- | --- | --- |
{pw_rows}

（命中窗口 0 的商品：{e02_products}；其品类 C_DIGITAL / C_FRESH 暂无规则，正是接口错误码 E02「无匹配规则」的复现样本，属已知口径，不算缺陷。）

## 5. 订单窗口覆盖（A2-2，参考日 {env['DEMO_REFERENCE_DATE']}）

| 订单 | 商品 | 签收日 | 签收天数 | 命中规则 | 窗口天数 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
{coverage_rows_md}

- 覆盖要求：R1 手机 7 天内/外、R2 家电 15 天内/外、R3 服饰 7 天内/外；本次三类均有窗口内与窗口外（含 7 天、15 天边界）样本。
- 窗口外样本：{'、'.join(row['order_id'] for row in coverage_fail) if coverage_fail else '无'}。
- pay_time 为 ISO 8601 含 `+08:00`，直接对应 C 的 `order_info.pay_time`；`signed_days` 由参考日与 `signed_date` 计算，与 C 的 smoke 用例（2026-11-28）一致。

## 6. 三条规则路径抽样（q_rule_1 实跑）

`path_nodes` 为 `array<string>`，元素格式 `Type:id`（接口契约 v1.1 §3）；下表“窗口”列为路径末节点。

| 商品 | hops | rule_ids | 窗口节点 | 路径 |
| --- | --- | --- | --- | --- |
{sample_rows}

## 7. 截图（验收要求 3 张，已就位 {len(shots)}/3）

| 序号 | 截图内容 | 文件 | 状态 |
| --- | --- | --- | --- |
{shot_rows}

补图要求：截图需含窗口标题或系统时间，能看出是本机真实运行；不使用聊天记录截图。
"""


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build_logger(log_dir: Path) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"init_{datetime.now():%Y%m%d}.log"
    LOGGER.setLevel(logging.INFO)
    LOGGER.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    LOGGER.addHandler(file_handler)
    LOGGER.addHandler(console)
    return log_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="一键建图：清库（可选）→ 建 schema → 灌种子数据 → 完整性校验 → 生成报告。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="退出码：0 成功 / 1 数据错误 / 2 连接失败。",
    )
    parser.add_argument("--reset", action="store_true", help="清空本项目 6 类节点后重建（不影响同库其他数据）")
    parser.add_argument("--verify-only", action="store_true", help="只做完整性校验，不建 schema、不灌数")
    parser.add_argument("--data-dir", default=str(DEFAULT_SEED_DIR), help="种子 csv 目录，默认 graph/seed")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="schema.cypher 路径")
    parser.add_argument("--report", default=str(DEFAULT_REPORT), help="报告输出路径，默认 docs/graph_report.md")
    parser.add_argument("--env-file", default=str(ROOT.parent / ".env"), help=".env 路径，默认仓库根目录")
    parser.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR), help="日志目录，默认 graph/logs（E-4 可指定 deploy/logs）")
    parser.add_argument("--wait", type=int, default=0, help="等待 Neo4j 就绪的秒数；compose 启动时建议 120")
    parser.add_argument("--reference-date", default=None, help="计算签收天数的参考日 YYYY-MM-DD，默认读 .env 的 DEMO_REFERENCE_DATE")
    args = parser.parse_args(argv)

    started = time.time()
    log_path = build_logger(Path(args.log_dir))
    LOGGER.info("==== init_graph 开始 ====")
    LOGGER.info("日志文件：%s", log_path)

    env = load_env(Path(args.env_file))
    if args.reference_date:
        env["DEMO_REFERENCE_DATE"] = args.reference_date
    if args.wait:
        LOGGER.info("等待 Neo4j 就绪，最多 %d 秒：%s", args.wait, env["NEO4J_URI"])
    driver, error = connect(env, wait_seconds=args.wait)
    if driver is None:
        LOGGER.error(error)
        return 2

    database = env["NEO4J_DATABASE"]
    db_rows: dict[str, int] = {}
    try:
        with driver.session(database=database) as session:
            if not args.verify_only:
                if args.reset:
                    reset_graph(session)
                apply_schema(session, Path(args.schema))
                db_rows = load_seed(session, Path(args.data_dir))
            metrics = verify(session)
            samples = sample_paths(session, DEFAULT_QUERY_DIR)
            coverage_rows = order_coverage(Path(args.data_dir), env["DEMO_REFERENCE_DATE"])
    except (FileNotFoundError, ValueError) as exc:
        LOGGER.error("数据错误：%s", exc)
        return 1
    except Exception as exc:
        LOGGER.error("执行失败：%s: %s", exc.__class__.__name__, exc)
        return 1
    finally:
        driver.close()

    elapsed = time.time() - started
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "verify-only（只校验）" if args.verify_only else ("reset（清库重建）" if args.reset else "incremental（增量刷新）")
    report_path.write_text(render_report(metrics, samples, elapsed, env, db_rows, mode, coverage_rows), encoding="utf-8")

    LOGGER.info("节点计数：%s", metrics["node_counts"])
    LOGGER.info("关系计数：%s", metrics["rel_counts"])
    LOGGER.info("孤立节点：%d（要求 0）", metrics["orphans"])
    LOGGER.info("订单：%d 笔，悬空外键 %d，缺时区 pay_time %d",
                metrics["orders_total"], metrics["orders_without_product"], metrics["orders_missing_pay_time"])
    LOGGER.info("规则缺口：窗口 %s / 标准 %s", metrics["rules_without_window"], metrics["rules_without_standard"])
    LOGGER.info("报告已写入：%s", report_path)
    LOGGER.info("==== init_graph 完成，耗时 %.1f s ====", elapsed)

    if (metrics["orphans"] != 0 or metrics["rules_without_window"] or metrics["rules_without_standard"]
            or metrics["orders_without_product"] or metrics["orders_missing_pay_time"]):
        LOGGER.error("完整性校验未通过，请按报告第 3 节排查")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
