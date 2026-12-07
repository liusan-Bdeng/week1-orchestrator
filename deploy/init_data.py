"""E-4 容器入口，复用 A-2 校验与 A-4 原始导入逻辑。"""
import argparse
import csv
import logging
import re
import sys
from pathlib import Path

from neo4j.exceptions import AuthError, Neo4jError, ServiceUnavailable, SessionExpired

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from graph import init_graph as week1
from graph.seed import check_seed as check_week1
from graph.week2 import init_graph as week2
from graph.week2.seed import check_seed as check_week2

SNAPSHOTS = {
    "week1": (week1, check_week1, (33, 28)),
    "week2": (week2, check_week2, (38, 33)),
}

# A-1 约定的业务主键，仅用于验证种子和检测唯一约束冲突。
KEYS = {
    "Category": ("categories", "category_id"),
    "Product": ("products", "product_id"),
    "Rule": ("rules", "rule_id"),
    "Window": ("windows", "window_id"),
    "Standard": ("standards", "standard_id"),
    "Order": ("orders", "order_id"),
}


def seed_keys(folder, damage_slug):
    keys = {}
    for label, (table, key) in KEYS.items():
        path = folder / f"{table}.csv"
        if table == "orders" and not path.exists():
            keys[label] = []
            continue
        with path.open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        if label == "Window":
            values = ["W_" + row["rule_id"].strip() for row in rows]
        elif label == "Standard":
            values = [f"S_{row['rule_id'].strip()}_{damage_slug[row['damage_type'].strip()]}" for row in rows]
        else:
            values = [row[key].strip() for row in rows]
        if len(set(values)) != len(values):
            raise ValueError(f"{table}.csv 含重复的 {key}")
        keys[label] = values
    return keys


# A-4 的导入语句使用固定的节点模式。E-4 在写入和匹配时都限定项目标签。
SEED_NODE = re.compile(r"\((\w+):(" + "|".join(week1.PROJECT_LABELS) + r")(?=[\s{)])")


class ProjectSeedTransaction:
    def __init__(self, tx):
        self.tx = tx

    def run(self, query, **parameters):
        scoped = SEED_NODE.sub(r"(\1:\2:EcommerceSeed", query)
        return self.tx.run(scoped, **parameters)


def node_ids(tx):
    return [row["id"] for row in tx.run(
        "MATCH (n:EcommerceSeed) RETURN elementId(n) AS id ORDER BY id"
    )]


def reject_unowned_catalog_keys(tx, keys):
    for label in ("Category", "Product", "Rule"):
        _, key = KEYS[label]
        conflict = tx.run(
            f"MATCH (n:{label}) WHERE n.{key} IN $keys AND NOT n:EcommerceSeed "
            f"RETURN n.{key} AS key LIMIT 1",
            keys=keys[label],
        ).single()
        if conflict:
            raise ValueError(f"{label} 键 {conflict['key']} 已被无项目标签的数据使用。请保留原库并在独立卷导入。")


def import_seed(tx, folder, keys, confirmed, graph, expected):
    reject_unowned_catalog_keys(tx, keys)
    if confirmed is not None:
        if node_ids(tx) != confirmed:
            raise ValueError("待删除节点已变化，请重新确认")
        tx.run(
            "MATCH (a:EcommerceSeed)-[r]->(b:EcommerceSeed) "
            "WHERE elementId(a) IN $ids AND elementId(b) IN $ids AND type(r) IN $types DELETE r",
            ids=confirmed, types=graph.PROJECT_REL_TYPES,
        ).consume()
        # 外部关系会阻止 DELETE，Neo4j 会回滚本次删除和导入。
        tx.run("MATCH (n:EcommerceSeed) WHERE elementId(n) IN $ids DELETE n", ids=confirmed).consume()
    graph.load_seed(ProjectSeedTransaction(tx), folder)
    nodes = tx.run("MATCH (n:EcommerceSeed) RETURN count(n) AS total").single()["total"]
    relations = tx.run(
        "MATCH (:EcommerceSeed)-[r]->(:EcommerceSeed) WHERE type(r) IN $types RETURN count(r) AS total",
        types=graph.PROJECT_REL_TYPES,
    ).single()["total"]
    if expected is not None and (nodes, relations) != expected:
        raise ValueError(
            f"数据与当前快照不一致（实际 {nodes}/{relations}，应为 {expected[0]}/{expected[1]}）。"
            "本次导入已回滚。请使用新数据卷，或备份后交互确认重置项目种子。"
        )
    return nodes, relations


def main():
    parser = argparse.ArgumentParser(description="校验 A-2，应用 A-1 并通过 A-4 导入正式数据")
    parser.add_argument("--snapshot", choices=SNAPSHOTS, default="week1", help="选用第一周或第二周种子")
    parser.add_argument("--seed-dir", type=Path, help="覆盖所选快照的种子 CSV 目录")
    parser.add_argument("--reset", action="store_true", help="显示种子节点数量并确认后重建")
    args = parser.parse_args()
    graph, check_seed, expected = SNAPSHOTS[args.snapshot]
    folder = args.seed_dir or graph.DEFAULT_SEED_DIR
    if args.seed_dir:
        expected = None
    logs = ROOT / "deploy/logs"
    logs.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[logging.StreamHandler(), logging.FileHandler(logs / "init_data.log", encoding="utf-8")])
    env = graph.load_env(ROOT / ".env")
    driver, error = graph.connect(env)
    if driver is None:
        logging.error("%s", error)
        return 2
    try:
        if check_seed.main(["--data-dir", str(folder)]):
            raise ValueError("A-2 校验失败，见上方文件与行检查结果")
        keys = seed_keys(folder, graph.DAMAGE_SLUG)
        with driver.session(database=env["NEO4J_DATABASE"]) as session:
            confirmed = None
            if args.reset:
                confirmed = node_ids(session)
                logging.info("将删除 %d 个项目种子节点并重建", len(confirmed))
                if input("输入 RESET 确认：").strip() != "RESET":
                    raise ValueError("操作已取消")
            graph.apply_schema(session, graph.DEFAULT_SCHEMA)
            nodes, rels = session.execute_write(import_seed, folder, keys, confirmed, graph, expected)
        logging.info("导入完成，项目节点 %d，项目关系 %d", nodes, rels)
        return 0
    except (ServiceUnavailable, SessionExpired, AuthError) as exc:
        logging.error("连接失败：%s", exc)
        return 2
    except (Neo4jError, OSError, ValueError, KeyError, EOFError, csv.Error) as exc:
        logging.error("导入失败：%s", exc)
        return 1
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
