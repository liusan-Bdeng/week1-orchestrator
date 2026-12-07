#!/usr/bin/env python3
"""A2 验收三条的现场演示脚本（给组长看的 PASS/FAIL 清单）。

对应验收要点：
① 三条 Cypher 现场跑通，四字段名逐字一致；P999 返回空结果 + E02，不崩、不 500；
② init_graph --reset 连跑两次幂等，孤立节点 0，orders 10 笔且外键合法；
③ 向量基线任给 query 返回 top-5，每条带 rule_id，与 tasks.json 同批可跑。

用法（先确保 Neo4j 已启动）：
    docker start neo4j-w2
    python eval/a2_acceptance_demo.py


脚本只读/重建本项目 6 类标签，不碰同库其他数据；口径按 D2-1 对齐后的 28+N / 23+N 校验。
证据日志写到 docs/a2_acceptance_demo_YYYYMMDD_HHMMSS.log。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from graph.retrieval import load_env, validate_path  # noqa: E402

SEED = ROOT / "graph" / "seed"
PY = sys.executable
RESULTS: list[tuple[str, bool, str]] = []


def log(line: str = "") -> None:
    print(line, flush=True)


def mark(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    log(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def add_block(title: str) -> None:
    log("\n" + "=" * 78)
    log(title)
    log("=" * 78)


def connect():
    try:
        from neo4j import GraphDatabase
    except ImportError:
        log("未安装 neo4j 驱动：pip install -r graph/requirements.txt")
        return None
    env = load_env(ROOT / ".env")
    password = env.get("NEO4J_PASSWORD", "")
    if not password or password.startswith("change_me"):
        log("NEO4J_PASSWORD 未配置：确认仓库根目录的 .env 存在")
        return None
    try:
        # notifications_min_severity="OFF"：空库/半灌数时不再刷 UnknownLabel/Property 警告
        try:
            driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password),
                                            notifications_min_severity="OFF")
        except TypeError:  # 老版本驱动不认该参数
            driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
        driver.verify_connectivity()
        return driver, env
    except Exception as exc:
        log(f"连不上 {env['NEO4J_URI']}：{exc.__class__.__name__}: {exc}")
        log("先启动 Neo4j：docker start neo4j-w2（或按 README 用 docker run）")
        return None


def ensure_data(driver, env) -> None:
    """空库先灌数：否则第①段查询必然 0 行（第 2 周实际踩过）。"""
    with driver.session(database=env["NEO4J_DATABASE"]) as session:
        count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
    if count:
        log(f"当前库已有 {count} 个节点，直接进入演示（要重建可在下一步看 --reset 结果）")
        return
    log("当前是空库，先自动执行一次 init_graph.py --reset 灌数……")
    code, metrics, out = run_init()
    if code != 0:
        log(out[-2000:])
        log("自动灌数失败，请手动执行：python graph/init_graph.py --reset")
        return
    log(f"自动灌数完成：{metrics['node_total']} 节点 / {metrics['rel_total']} 关系")


# ---------------------------------------------------------------------------
# ① 三条查询 + P999
# ---------------------------------------------------------------------------
def check_queries(driver, env) -> None:
    add_block("① 三条 Cypher 现场跑通 + P999 空结果 + E02")
    expected_keys = {"path_nodes", "path_rels", "hops", "rule_ids"}
    cases = [
        ("q_rule_1.cypher", {"product_id": "P001"}, 1),
        ("q_rule_2.cypher", {"product_id": "P001", "damage_type": "裂痕"}, 1),
        ("q_rule_3.cypher", {"product_id": "P002", "damage_type": None}, 4),
    ]
    with driver.session(database=env["NEO4J_DATABASE"]) as session:
        for filename, params, expected_rows in cases:
            query = (ROOT / "graph" / "queries" / filename).read_text(encoding="utf-8")
            rows = [record.data() for record in session.run(query, **params)]
            keys_ok = bool(rows) and set(rows[0].keys()) == expected_keys
            all_valid = all(validate_path(row) for row in rows)
            ok = len(rows) == expected_rows and keys_ok and all_valid
            sample = rows[0] if rows else {}
            mark(
                f"{filename} 返回四字段 / 不变量",
                ok,
                f"rows={len(rows)} keys={sorted(sample.keys())} hops={sample.get('hops')} "
                f"path={sample.get('path_nodes')}",
            )
            log(f"    params={params}")
            log(f"    {json.dumps(sample, ensure_ascii=False)}")

        # P999：查询层 0 行，不抛异常
        query = (ROOT / "graph" / "queries" / "q_rule_3.cypher").read_text(encoding="utf-8")
        rows = [record.data() for record in session.run(query, product_id="P999", damage_type="裂痕")]
        mark("P999 在 Cypher 层返回 0 行、不抛异常", rows == [], f"rows={len(rows)}")

    # 节点层：retrieve 返回空数组 + E02，CLI 退出码 0
    proc = run([PY, "graph/retrieval.py", "--product-id", "P999", "--damage-types", "裂痕"])
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {}
    ok = (
        proc.returncode == 0
        and payload.get("error") == "E02"
        and payload.get("path_nodes") == []
        and payload.get("path_rels") == []
        and payload.get("hops") == 0
        and payload.get("rule_ids") == []
    )
    mark("P999 节点层返回空数组 + error=E02，不崩、不 500", ok,
         f"exit={proc.returncode} error={payload.get('error')} hops={payload.get('hops')}")
    log(f"    {json.dumps(payload, ensure_ascii=False)}")


# ---------------------------------------------------------------------------
# ② init_graph --reset 两次幂等
# ---------------------------------------------------------------------------
def parse_init(output: str) -> dict:
    node_line = next((line for line in output.splitlines() if "节点计数：" in line), "")
    rel_line = next((line for line in output.splitlines() if "关系计数：" in line), "")
    orphan_line = next((line for line in output.splitlines() if "孤立节点：" in line), "")
    order_line = next((line for line in output.splitlines() if "订单：" in line), "")
    nodes = ast.literal_eval(node_line.split("节点计数：", 1)[1].strip()) if node_line else {}
    rels = ast.literal_eval(rel_line.split("关系计数：", 1)[1].strip()) if rel_line else {}
    orphan_match = re.search(r"孤立节点：(\d+)", orphan_line)
    order_match = re.search(r"订单：(\d+) 笔，悬空外键 (\d+)，缺时区 pay_time (\d+)", order_line)
    return {
        "nodes": nodes,
        "node_total": sum(nodes.values()),
        "rels": rels,
        "rel_total": sum(rels.values()),
        "orphans": int(orphan_match.group(1)) if orphan_match else None,
        "orders": int(order_match.group(1)) if order_match else None,
        "bad_fk": int(order_match.group(2)) if order_match else None,
        "bad_pay_time": int(order_match.group(3)) if order_match else None,
    }


def run_init(data_dir: Path | None = None, report: Path | None = None, log_dir: Path | None = None) -> tuple[int, dict, str]:
    cmd = [PY, "graph/init_graph.py", "--reset"]
    if data_dir:
        cmd += ["--data-dir", str(data_dir)]
    if report:
        cmd += ["--report", str(report)]
    if log_dir:
        cmd += ["--log-dir", str(log_dir)]
    proc = run(cmd)
    output = proc.stdout + proc.stderr
    return proc.returncode, parse_init(output), output


def check_idempotent() -> None:
    add_block("② init_graph --reset 连跑两次幂等 + 10 笔订单外键")
    first_code, first, first_out = run_init()
    second_code, second, second_out = run_init()
    same = first == second
    ok = (
        first_code == 0 and second_code == 0
        and first["node_total"] == 38 and first["rel_total"] == 33
        and first["orphans"] == 0 and first["orders"] == 10
        and first["bad_fk"] == 0 and first["bad_pay_time"] == 0
        and same
    )
    mark("第 1 次 --reset：38 节点 / 33 关系 / 孤立 0 / 订单 10 / 外键 0 悬空", 
         first_code == 0 and first["node_total"] == 38 and first["rel_total"] == 33
         and first["orphans"] == 0 and first["orders"] == 10 and first["bad_fk"] == 0,
         f"exit={first_code} nodes={first['node_total']} rels={first['rel_total']} "
         f"orphans={first['orphans']} orders={first['orders']} bad_fk={first['bad_fk']}")
    mark("第 2 次 --reset：计数与第 1 次完全一致（幂等）", same,
         f"nodes={second['node_total']} rels={second['rel_total']} "
         f"orphans={second['orphans']} orders={second['orders']}")
    log("    节点明细：" + json.dumps(first["nodes"], ensure_ascii=False))
    log("    关系明细：" + json.dumps(first["rels"], ensure_ascii=False))

    proc = run([PY, "graph/verify_week2.py", "--json", "docs/verify_week2.json"])
    verify_ok = proc.returncode == 0 and "16 项通过，0 项失败" in proc.stdout
    mark("verify_week2.py 逐项校验 16/16 PASS", verify_ok,
         "38/33、孤立 0、规则 3/3、订单外键 0、约束 3、索引 2、两次读一致")
    log("\n".join(line for line in proc.stdout.splitlines()[-4:]))
    log("\n口径提示：清单写的“33 节点 / 28 关系”是第 1 周口径（9 条标准 + 3 笔订单）；"
        "本周按 D2-1 标注对齐后标准为 7 条、订单 10 笔，所以是 38 / 33（28+N / 23+N）。")



# ---------------------------------------------------------------------------
# ③ 向量基线 top-5 + tasks.json 同批
# ---------------------------------------------------------------------------
def check_baseline() -> None:
    add_block("③ 纯向量基线：任给 query → top-5，每条带 rule_id；tasks.json 同批")
    sample_query = "手机屏幕有明显裂痕，签收 3 天，能退换吗"
    proc = run([PY, "graph/baseline/query.py", "--query", sample_query, "--top-k", "5"])
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {}
    results = payload.get("results") or []
    ok = (
        proc.returncode == 0
        and len(results) == 5
        and all(item.get("rule_id") and item.get("chunk_id") and "score" in item for item in results)
    )
    mark("sample query 返回 top-5，每条带 rule_id/chunk_id/score", ok,
         f"exit={proc.returncode} n={len(results)} rules={[item.get('rule_id') for item in results]}")
    for item in results:
        log(f"    #{item['rank']} {item['rule_id']} {item['damage_type']} "
            f"score={item['score']} {item['chunk_id']}")
    log("    组长可现场换 query：python graph/baseline/query.py --query \"<组长给的句子>\" --top-k 5")

    proc = run([PY, "graph/baseline/run_tasks.py"])
    summary_path = ROOT / "eval" / "vector_baseline_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    ok = (
        proc.returncode == 0
        and summary.get("task_total") == 20
        and summary.get("task_with_rule") == 16
        and summary.get("hit_at_5", 0) >= 12
    )
    mark("tasks.json 20 条同批跑出 top-5（16 条有规则，hit@5 ≥ 12）", ok,
         f"total={summary.get('task_total')} with_rule={summary.get('task_with_rule')} "
         f"hit@1={summary.get('hit_at_1')} hit@5={summary.get('hit_at_5')} mrr={summary.get('mrr')}")
    log(f"    逐条结果：eval/vector_baseline_top5.jsonl（20 行，每行 top-5）")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A2 验收三条现场演示（PASS/FAIL）")
    args = parser.parse_args(argv)

    started = datetime.now()
    log(f"A2 验收演示　{started:%Y-%m-%d %H:%M:%S}")
    log("工作目录：" + str(ROOT))

    connection = connect()
    if connection is None:
        return 2
    driver, env = connection
    try:
        ensure_data(driver, env)
        check_queries(driver, env)
    finally:
        driver.close()
    check_idempotent()
    check_baseline()

    add_block("汇总")
    failed = [name for name, ok, _ in RESULTS if not ok]
    for name, ok, detail in RESULTS:
        log(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  | {detail}" if detail else ""))
    log("-" * 78)
    log(f"共 {len(RESULTS)} 项，通过 {len(RESULTS) - len(failed)}，失败 {len(failed)} → "
        f"{'PASS' if not failed else 'FAIL'}")

    log_path = ROOT / "docs" / f"a2_acceptance_demo_{started:%Y%m%d_%H%M%S}.log"
    # 把本次输出再落一份（重跑上面的 print 已输出到终端；这里用简单方式记录结果表）
    log_path.write_text(
        "\n".join(
            [f"A2 验收演示 {started:%Y-%m-%d %H:%M:%S}", f"工作目录：{ROOT}", ""]
            + [f"{'PASS' if ok else 'FAIL'}\t{name}\t{detail}" for name, ok, detail in RESULTS]
            + ["", f"共 {len(RESULTS)} 项，通过 {len(RESULTS) - len(failed)}，失败 {len(failed)}"]
        ),
        encoding="utf-8",
    )
    log(f"\n结果清单：{log_path}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
