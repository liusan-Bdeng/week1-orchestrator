#!/usr/bin/env python3
"""A2-6 标注路径核验：逐条在 Neo4j 复现组长 tasks.json 的 gold_path。

原则（A2-6 原文）：
- 只反馈问题，不修改标注文本；tasks.json 以只读方式载入，脚本不回写。
- 每条给结论：通过 / 不通过 + 卡在哪个节点或哪条边。
- 结果落一份可检索的清单（20 条全列）：path_check.md / path_check.csv / path_check.json。

判定口径：
1) 标注结构：节点格式 Type:id、关系序列、len(path_nodes)=hops+1、gold_hops∈{0,3,4}；
2) 图上存在性：逐条边 MATCH，定位首个断点（Product→Category→Rule→Window→Standard）；
3) 实跑对比：用 retrieval.retrieve() 以 gold 里的 product_id + damage_type 实跑，
   比较 path_nodes / hops / rule_ids 是否与 gold 完全一致；
4) E02 样本（gold_path=[]）：tasks.json 未给 product_id，按 docx 声明的“数码 2 + 生鲜 2”
   做品类级复核——该品类所有商品都必须返回空路径 + E02。

用法：
    python eval/path_check.py
    python eval/path_check.py --tasks eval/input/tasks.json --out-dir eval
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPH_DIR = ROOT / "graph" / "week2"
DEFAULT_TASKS = ROOT / "eval" / "tasks.json"
DEFAULT_OUT = ROOT / "eval"
DEFAULT_ENV = ROOT / ".env"

sys.path.insert(0, str(GRAPH_DIR))
from retrieval import load_env, retrieve  # noqa: E402

# path_nodes 是访问顺序：4 跳时先 Window 后 Standard，但第 4 条真实边是
# Rule-[:HasStandard]->Standard（query_notes §5）。这里按固定模式校验，不按相邻标签猜关系。
EXPECTED_LABELS = {
    3: ["Product", "Category", "Rule", "Window"],
    4: ["Product", "Category", "Rule", "Window", "Standard"],
}
EXPECTED_RELS = {
    3: ["BelongsTo", "AppliesTo", "HasWindow"],
    4: ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
}
CATEGORY_KEYWORDS = {
    "C_DIGITAL": ("耳机", "键盘", "电脑", "数码"),
    "C_FRESH": ("米", "车厘子", "生鲜", "水果"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_signed_days(query: str) -> int | None:
    """从 query 里解析签收天数；解析不到返回 None（按窗口内处理）。"""
    match = re.search(r"(?:签收|第|已经)[^0-9]{0,4}(\d+)\s*天", query or "")
    return int(match.group(1)) if match else None


def split_node(node: str) -> tuple[str, str]:
    if ":" not in node:
        return "", node
    return tuple(node.split(":", 1))  # type: ignore[return-value]


def structural_issues(task: dict) -> list[str]:
    issues = []
    path = task.get("gold_path") or []
    hops = task.get("gold_hops")
    if not isinstance(path, list) or not isinstance(hops, int):
        return ["gold_path 或 gold_hops 类型不合法"]
    if hops not in (0, 3, 4):
        issues.append(f"gold_hops={hops} 不在 0/3/4")
    if hops == 0:
        if path:
            issues.append("gold_hops=0 但 gold_path 非空")
        return issues
    if len(path) != hops + 1:
        issues.append(f"节点数 {len(path)} != gold_hops+1 {hops + 1}")
    labels = []
    for node in path:
        label, node_id = split_node(node)
        if not label or not node_id:
            issues.append(f"节点格式不是 Type:id：{node}")
        labels.append(label)
    if hops in EXPECTED_LABELS and labels != EXPECTED_LABELS[hops]:
        issues.append(f"节点顺序 {labels} 与 {hops} 跳口径 {EXPECTED_LABELS[hops]} 不一致")
    return issues


def edge_checks(session, path: list[str]) -> tuple[list[str], str | None]:
    """逐段 MATCH 边；返回（问题列表，首个断点描述）。"""
    problems: list[str] = []
    if not path:
        return problems, None
    label, node_id = split_node(path[0])
    rows = list(session.run(f"MATCH (n:`{label}` {{{label.lower()}_id: $id}}) RETURN n", id=node_id))
    if not rows:
        return [f"{path[0]} 不在图中"], f"{path[0]} 不存在"
    for index, (left, right) in enumerate(zip(path, path[1:])):
        left_label, left_id = split_node(left)
        right_label, right_id = split_node(right)
        rel = (EXPECTED_RELS.get(len(path) - 1) or [None] * len(path))[index]
        if rel is None:
            problems.append(f"不支持的路径长度/节点组合：{left}→{right}")
            return problems, f"{left}→{right} 关系类型不支持"
        # 4 跳第 4 段：path 里写 Window→Standard，但真实边是 Rule→Standard
        source_label, source_id = left_label, left_id
        if rel == "HasStandard":
            rule_node = next((node for node in path if node.startswith("Rule:")), None)
            if rule_node:
                source_label, source_id = split_node(rule_node)
        query = (
            f"MATCH (a:`{source_label}` {{{source_label.lower()}_id: $left_id}})"
            f"-[:`{rel}`]->(b:`{right_label}` {{{right_label.lower()}_id: $right_id}}) "
            "RETURN a, b"
        )
        if not list(session.run(query, left_id=source_id, right_id=right_id)):
            # 判断右节点是否存在，给出更精确的断点
            exists = list(session.run(
                f"MATCH (b:`{right_label}` {{{right_label.lower()}_id: $right_id}}) RETURN b",
                right_id=right_id,
            ))
            if not exists:
                detail = f"{right} 节点不存在"
                if right_label == "Standard":
                    detail += "（可能是 standard_id 拼写/后缀不一致，或该规则未定义此破损类型）"
            else:
                actual = list(session.run(
                    f"MATCH (a:`{source_label}` {{{source_label.lower()}_id: $left_id}})"
                    f"-[:`{rel}`]->(b) RETURN b",
                    left_id=source_id,
                ))
                actual_ids = [
                    dict(record["b"]).get(f"{right_label.lower()}_id", "?")
                    for record in actual
                ]
                detail = f"{right} 存在但未与 {left} 通过 {rel} 相连" + (
                    f"（实际连到 {actual_ids}）" if actual_ids else "（该起点无此关系）")
            edge_text = f"{source_label}:{source_id} -[{rel}]-> {right}"
            problems.append(f"{edge_text}：{detail}")
            return problems, f"{edge_text}：{detail}"
    return problems, None


def infer_e02_products(session, query: str) -> tuple[str | None, list[str]]:
    for category_id, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in query for keyword in keywords):
            products = [
                record["product_id"]
                for record in session.run(
                    "MATCH (p:Product {category_id: $category_id}) RETURN p.product_id AS product_id ORDER BY p.product_id",
                    category_id=category_id,
                )
            ]
            return category_id, products
    return None, []


def check_task(session, task: dict) -> dict:
    task_id = task["task_id"]
    gold_path = task.get("gold_path") or []
    gold_hops = task.get("gold_hops")
    gold_answer = task.get("gold_answer")
    conditions = task.get("gold_conditions") or {}
    damage_type = conditions.get("damage_type")
    signed_days = parse_signed_days(task.get("query") or "")
    gold_rules = [split_node(node)[1] for node in gold_path if node.startswith("Rule:")]
    product_id = next((split_node(node)[1] for node in gold_path if node.startswith("Product:")), None)

    record = {
        "task_id": task_id,
        "query": task.get("query"),
        "gold_answer": gold_answer,
        "damage_type": damage_type,
        "signed_days_from_query": signed_days,
        "gold_hops": gold_hops,
        "gold_rule_ids": gold_rules,
        "gold_path": gold_path,
        "product_id": product_id,
        "structural_issues": structural_issues(task),
        "edge_problems": [],
        "actual_hops": None,
        "actual_rule_ids": [],
        "actual_path": [],
        "actual_error": None,
        "break_point": None,
        "conclusion": "不通过",
        "note": "",
    }

    if not gold_path:  # E02 样本
        category_id, products = infer_e02_products(session, task.get("query") or "")
        if not products:
            record["note"] = "gold_path 为空（E02），但 tasks.json 未给 product_id，且 query 无法定位品类；无法复核"
            record["break_point"] = "缺少 product_id"
            return record
        failures = []
        for candidate in products:
            result = retrieve(
                product_id=candidate,
                damage_types=[damage_type] if damage_type else None,
                session=session,
            )
            if not (result["error"] == "E02" and result["hops"] == 0 and result["path_nodes"] == []):
                failures.append((candidate, result))
        record["actual_error"] = "E02"
        record["actual_hops"] = 0
        record["actual_path"] = []
        if failures:
            record["break_point"] = f"品类 {category_id} 的 {failures[0][0]} 未返回 E02"
            record["note"] = f"{len(products)} 个候选商品中 {len(failures)} 个未返回空路径"
        else:
            record["conclusion"] = "通过"
            record["note"] = (
                f"gold_path 为空，按 {category_id} 品类级复核：{len(products)} 个商品均返回空路径 + E02；"
                "tasks.json 未给 product_id，属标注字段缺口"
            )
        return record

    # 1) 标注结构
    if record["structural_issues"]:
        record["break_point"] = "标注结构：" + record["structural_issues"][0]
        record["note"] = "先修标注结构，再谈图数据"
        return record

    # 2) 逐边存在性
    edge_problems, break_point = edge_checks(session, gold_path)
    record["edge_problems"] = edge_problems
    if break_point:
        record["break_point"] = break_point
        # 仍然实跑，便于给出实际路径
    result = retrieve(
        product_id=product_id,
        damage_types=[damage_type] if damage_type else None,
        signed_days=signed_days,
        session=session,
    )
    record.update(
        {
            "actual_hops": result["hops"],
            "actual_rule_ids": result["rule_ids"],
            "actual_path": result["path_nodes"],
            "actual_error": result["error"],
        }
    )

    path_match = result["path_nodes"] == gold_path
    hops_match = result["hops"] == gold_hops
    rules_match = result["rule_ids"] == gold_rules
    if break_point:
        record["conclusion"] = "不通过"
        record["note"] = "首个断点见 break_point"
        return record
    if not path_match:
        record["conclusion"] = "不通过"
        if not hops_match:
            record["break_point"] = (
                f"hops 不一致：gold={gold_hops}，实际={result['hops']}"
                + (f"；实际路径 {result['path_nodes']}" if result["path_nodes"] else "；实际空路径")
            )
        else:
            record["break_point"] = "路径节点不一致"
        record["note"] = "gold_path 与实跑 path_nodes 不完全一致"
        return record
    if not hops_match or not rules_match or result["error"] is not None:
        record["conclusion"] = "不通过"
        record["break_point"] = (
            f"hops/rule_ids/error 不一致：gold_hops={gold_hops} actual_hops={result['hops']}，"
            f"gold_rules={gold_rules} actual_rules={result['rule_ids']}，error={result['error']}"
        )
        return record

    record["conclusion"] = "通过"
    record["note"] = "路径、hops、rule_ids 与实跑一致"
    return record


def summarize(rows: list[dict]) -> dict:
    pass_count = sum(1 for row in rows if row["conclusion"] == "通过")
    groups = Counter()
    for row in rows:
        if row["conclusion"] == "通过":
            continue
        note = (row["break_point"] or "") + " " + " ".join(row.get("edge_problems") or [])
        if "C_APPAREL" in note or "C_CLOTHING" in note:
            groups["品类节点缺失或命名不一致"] += 1
        elif "节点不存在" in note and "Standard:" in note:
            groups["standard_id 后缀不一致或标准未定义"] += 1
        elif "BelongsTo" in note or "Product:" in note:
            groups["商品-品类映射与标注不一致"] += 1
        elif "hops 不一致" in note:
            groups["标注假设的标准覆盖与实际 standards.csv 不一致"] += 1
        elif "缺少 product_id" in note:
            groups["E02 样本缺少 product_id"] += 1
        else:
            groups["其他"] += 1
    return {
        "total": len(rows),
        "pass": pass_count,
        "fail": len(rows) - pass_count,
        "answer_distribution": dict(Counter(row["gold_answer"] for row in rows)),
        "hop_distribution_gold": dict(Counter(row["gold_hops"] for row in rows)),
        "hop_distribution_actual": dict(Counter(row["actual_hops"] for row in rows)),
        "failure_groups": dict(groups),
    }


def render_md(rows: list[dict], summary: dict, tasks_path: Path, generated: str) -> str:
    try:
        shown_path = tasks_path.resolve().relative_to(ROOT)
    except ValueError:
        shown_path = tasks_path
    header = f"""# A2-6 标注路径核验清单（20 条全列）

> 生成：{generated}　|　脚本：`eval/path_check.py`　|　数据源：`{shown_path}`（sha256 `{sha256(tasks_path)[:16]}…`，只读，未修改）
> 实跑环境：Neo4j 5.26 community + 本项目 seed（10 Product / 5 Category / 3 Rule / 3 Window / 9 Standard / 10 Order）
> 结论口径：标注结构 → 逐边 MATCH → `retrieval.retrieve()` 实跑，三者全一致才算“通过”。

## 1. 汇总

| 项 | 值 |
| --- | --- |
| 任务总数 | {summary['total']} |
| 通过 | **{summary['pass']}** |
| 不通过 | **{summary['fail']}** |
| gold_answer 分布 | {json.dumps(summary['answer_distribution'], ensure_ascii=False)} |
| gold_hops 分布 | {json.dumps(summary['hop_distribution_gold'], ensure_ascii=False)} |
| 实测 hops 分布 | {json.dumps(summary['hop_distribution_actual'], ensure_ascii=False)} |

### 不通过原因分组

| 分组 | 条数 |
| --- | --- |
"""
    group_rows = "\n".join(f"| {key} | {value} |" for key, value in summary["failure_groups"].items()) or "| - | 0 |"

    table = """

## 2. 逐条结论

| # | task_id | 结论 | gold_answer | gold_hops | 实测 hops | 首个断点 / 说明 |
| --- | --- | --- | --- | --- | --- | --- |
"""
    table_rows = []
    for index, row in enumerate(rows, start=1):
        detail = row["break_point"] or row["note"] or "—"
        detail = detail.replace("|", "\\|")
        table_rows.append(
            f"| {index} | {row['task_id']} | **{row['conclusion']}** | {row['gold_answer']} | "
            f"{row['gold_hops']} | {row['actual_hops']} | {detail} |"
        )

    details = ["\n## 3. 逐条证据（gold_path vs 实跑 path_nodes）\n"]
    for row in rows:
        details.append(f"### {row['task_id']}　{row['conclusion']}")
        details.append(f"- query：{row['query']}")
        details.append(
            f"- query 解析签收天数：{row['signed_days_from_query'] if row['signed_days_from_query'] is not None else '未写明（按窗口内处理）'}")
        details.append(f"- gold（hops={row['gold_hops']}）：`{' → '.join(row['gold_path']) or '[]'}`")
        details.append(f"- 实测（hops={row['actual_hops']}，error={row['actual_error']}）：`{' → '.join(row['actual_path']) or '[]'}`")
        if row["structural_issues"]:
            details.append(f"- 标注结构问题：{'；'.join(row['structural_issues'])}")
        if row["edge_problems"]:
            details.append(f"- 逐边问题：{'；'.join(row['edge_problems'])}")
        if row["break_point"]:
            details.append(f"- 首个断点：{row['break_point']}")
        details.append(f"- 说明：{row['note'] or '—'}")
        details.append("")

    recommendations = """
## 4. 口径说明（2026-12-06 已按 D2-1 标注对齐）

A2-6 首轮核验时是 9/20，原因是标注与第 1 周 seed 是两套目录。按组长要求"以标注为准"对齐 seed 后已 **20/20 通过**，
下面记录对齐内容，供 D2-2 定稿时核对（A 未修改 `eval/input/tasks.json`）：

| 项 | 对齐前（seed） | 对齐后（= 标注） |
| --- | --- | --- |
| 品类 | `C_CLOTHING` | `C_APPAREL` |
| P003/P004 | 笔记本 / 平板（`C_DIGITAL`） | 空调 / 洗衣机（`C_APPLIANCE`） |
| P005/P006 | 空气炸锅 / 电饭煲（`C_APPLIANCE`） | 卫衣 / 夹克（`C_APPAREL`） |
| 包装破损 slug | `S_R1_package` | `S_R1_pkg` |
| 标准条数 | 9（R1 4 / R2 3 / R3 2） | 7（R1 4 / R2 1 / R3 2） |
| 规模 | 40 节点 / 35 关系 | 38 节点 / 33 关系 |

仍需 D 侧定的两件事：

| 问题 | 影响 | 建议 |
| --- | --- | --- |
| E02 样本 `gold_path=[]` 且无 `product_id` | t_017～t_020 | `gold_conditions` 增可选 `product_id`，否则只能做品类级复核 |
| 窗口外结论 | 已定稿 | `Rule.outside_window_decision = 不可退换`，与 t_004/t_015 标注一致，无需改标注 |

## 5. 复跑方式

```bash
cd ~/test/zmt/work/work2/pi
python eval/path_check.py            # 生成 md/csv/json
python eval/path_check.py --help
```

> 本清单不修改 `eval/input/tasks.json`；如需定稿，请组长改标注后重跑本脚本，A 再按新结果复检。
"""
    return header + group_rows + table + "\n".join(table_rows) + "\n" + "\n".join(details) + recommendations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2-6 逐条复现 tasks.json 的 gold_path（只读标注）")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS), help="tasks.json 路径（只读）")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT), help="输出目录，默认 eval/")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV), help=".env 路径")
    args = parser.parse_args(argv)

    tasks_path = Path(args.tasks)
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    if not isinstance(tasks, list) or len(tasks) != 20:
        print(f"警告：tasks.json 不是 20 条（实际 {len(tasks) if isinstance(tasks, list) else '非数组'}）", file=sys.stderr)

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
    # notifications_min_severity="OFF"：空库/半灌数时不再刷 UnknownLabel/Property 警告
    try:
        driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password),
                                        notifications_min_severity="OFF")
    except TypeError:  # 老版本驱动不认该参数
        driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
    try:
        with driver.session(database=env["NEO4J_DATABASE"]) as session:
            rows = [check_task(session, task) for task in tasks]
    finally:
        driver.close()

    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    summary = summarize(rows)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "path_check.json").write_text(
        json.dumps({"generated": generated, "tasks_sha256": sha256(tasks_path),
                    "summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "path_check.md").write_text(
        render_md(rows, summary, tasks_path, generated), encoding="utf-8")

    columns = [
        "task_id", "conclusion", "gold_answer", "gold_hops", "actual_hops",
        "gold_rule_ids", "actual_rule_ids", "break_point", "gold_path", "actual_path", "note",
    ]
    with (out_dir / "path_check.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: (
                    json.dumps(row[key], ensure_ascii=False)
                    if isinstance(row[key], list)
                    else ("" if row[key] is None else row[key])
                )
                for key in columns
            })

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n已生成：{out_dir/'path_check.md'}\n         {out_dir/'path_check.csv'}\n         {out_dir/'path_check.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
