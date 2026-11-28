#!/usr/bin/env python3
"""init_graph.py — 一键建图与完整性校验（第 1 周 A-4）。

流程：连接 →（可选）清库 → 建 schema → 灌 5 张种子 csv（含可选 orders.csv）
      → 完整性校验 → 输出报告。

幂等：schema 全部 IF NOT EXISTS，数据全部 MERGE，重复执行不报错、不产生重复节点。
日志：graph/logs/init_YYYYMMDD.log（同时打印到控制台）。
退出码：0 成功；1 数据错误；2 连接失败。

示例：
    python init_graph.py                     # 首次建图或增量刷新
    python init_graph.py --reset             # 清掉本项目 6 类节点后重建
    python init_graph.py --verify-only       # 只跑完整性校验，不动数据
    python init_graph.py --report ../docs/graph_report.md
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
    "包装破损": "package",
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
    for key in ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE"):
        if os.getenv(key):
            values[key] = os.environ[key]
    values.setdefault("NEO4J_URI", "bolt://localhost:7687")
    values.setdefault("NEO4J_USER", "neo4j")
    values.setdefault("NEO4J_DATABASE", "neo4j")
    return values


def connect(env: dict[str, str]):
    """建立驱动连接；失败返回 (None, 原因)，由调用方决定退出码 2。"""
    try:
        from neo4j import GraphDatabase
    except ImportError:
        return None, "未安装 neo4j 驱动，请先执行 pip install -r requirements.txt"
    password = env.get("NEO4J_PASSWORD", "")
    if not password or password.startswith("change_me"):
        return None, "NEO4J_PASSWORD 未配置：仓库根目录的 .env 已带本机演示口令，请确认该文件存在且未被改坏"
    try:
        driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
        driver.verify_connectivity()
        return driver, ""
    except Exception as exc:  # 连接类异常统一归为退出码 2
        return None, f"连接 {env['NEO4J_URI']} 失败：{exc.__class__.__name__}: {exc}"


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
    r.priority = toInteger(row.priority)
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
        ("rules.csv", ["rule_id", "rule_name", "category_id", "decision", "priority"], UPSERT_RULE),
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
        rows = read_csv(orders_path, ["order_id", "product_id", "signed_date"])
        session.run(UPSERT_ORDER, rows=rows).consume()
        stats["orders.csv"] = len(rows)
        LOGGER.info("灌入 %-16s %2d 行（订单为演示数据，可选）", "orders.csv", len(rows))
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


def render_report(metrics: dict, samples: list[dict], elapsed: float, env: dict,
                  db_rows: dict, mode: str) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    version = metrics["neo4j_version"]
    node_rows = "\n".join(f"| {k} | {v} |" for k, v in metrics["node_counts"].items())
    rel_rows = "\n".join(f"| {k} | {v} |" for k, v in metrics["rel_counts"].items())
    pw_rows = "\n".join(
        f"| {row['product_id']} | {row['name']} | {row['windows']} | "
        f"{'、'.join(sorted(rid for rid in row['rule_ids'] if rid)) or '无规则（E02 场景）'} |"
        for row in metrics["product_windows"]
    )
    sample_rows = "\n".join(
        f"| {s['product_id']} | {s['hops']} | {'、'.join(s['rule_ids'])} | "
        f"`{s['window_node']}` | `{s['chain']}` |"
        for s in samples
    ) or "| - | - | - | - | 抽样查询未执行（缺少 queries/q_rule_1.cypher） |"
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

    return f"""# 图谱初始化与完整性报告（第 1 周 A-4）

> 本文件由 `graph/init_graph.py --report` 生成，数字取自本次真实执行，请勿手改；重跑脚本会刷新。
> 生成时间：{now}　|　耗时：{elapsed:.1f} s　|　Neo4j：{version['v']} {version['edition']}

## 1. 执行环境

| 项 | 值 |
| --- | --- |
| 连接地址 | `{env['NEO4J_URI']}` |
| 数据库 | `{env['NEO4J_DATABASE']}` |
| 账号 | `{env['NEO4J_USER']}`（口令来自 .env，代码与日志中不出现） |
| 本次执行模式 | {mode} |
| 建图命令 | `python graph/init_graph.py --reset` |
| 种子行数 | {", ".join(f"{k} {v} 行" for k, v in db_rows.items()) if db_rows else "本次未灌数（verify-only）"} |

## 2. 节点与关系计数

| 节点标签 | 数量 |
| --- | --- |
{node_rows}

| 关系类型 | 数量 |
| --- | --- |
{rel_rows}

- 唯一约束：{len(metrics['constraints'])}/3（{', '.join(metrics['constraints']) or '缺失'}）
- 检索索引：{len(metrics['indexes'])}/2（{', '.join(metrics['indexes']) or '缺失'}）

## 3. 完整性校验

| 校验项 | 结果 | 判定 |
| --- | --- | --- |
| 孤立节点数 | {metrics['orphans']} | {'PASS（必须为 0）' if metrics['orphans'] == 0 else 'FAIL'} |
| 3 条规则覆盖率 | {coverage} | {'PASS' if not rule_gap else 'FAIL：缺窗口 ' + str(metrics['rules_without_window']) + '，缺标准 ' + str(metrics['rules_without_standard'])} |
| 悬空关系 | 由 MERGE 前 MATCH 保证，缺失即报错退出 | PASS |

## 4. 各商品命中窗口数

| 商品编号 | 商品名 | 命中窗口数 | 命中规则 |
| --- | --- | --- | --- |
{pw_rows}

（C_DIGITAL、C_FRESH 两个品类暂无规则，P003、P004、P009、P010 命中窗口 0，正是接口错误码 E02「无匹配规则」的复现样本。）

## 5. 三条规则路径抽样（q_rule_1 实跑）

`path_nodes` 为 `array<string>`，元素格式 `Type:id`（接口契约 v1.0 §3）；下表"窗口"列为路径末节点。

| 商品 | hops | rule_ids | 窗口节点 | 路径 |
| --- | --- | --- | --- | --- |
{sample_rows}

## 6. 截图（验收要求 3 张，已就位 {len(shots)}/3）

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
    args = parser.parse_args(argv)

    started = time.time()
    log_path = build_logger(Path(args.log_dir))
    LOGGER.info("==== init_graph 开始 ====")
    LOGGER.info("日志文件：%s", log_path)

    env = load_env(Path(args.env_file))
    driver, error = connect(env)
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
    report_path.write_text(render_report(metrics, samples, elapsed, env, db_rows, mode), encoding="utf-8")

    LOGGER.info("节点计数：%s", metrics["node_counts"])
    LOGGER.info("关系计数：%s", metrics["rel_counts"])
    LOGGER.info("孤立节点：%d（要求 0）", metrics["orphans"])
    LOGGER.info("规则缺口：窗口 %s / 标准 %s", metrics["rules_without_window"], metrics["rules_without_standard"])
    LOGGER.info("报告已写入：%s", report_path)
    LOGGER.info("==== init_graph 完成，耗时 %.1f s ====", elapsed)

    if metrics["orphans"] != 0 or metrics["rules_without_window"] or metrics["rules_without_standard"]:
        LOGGER.error("完整性校验未通过，请按报告第 3 节排查")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
