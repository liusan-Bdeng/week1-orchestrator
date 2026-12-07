#!/usr/bin/env python3
"""graph/retrieval.py — A2-1 图谱检索节点（路径化返回 + rule_evidence）。

对外两种用法，字段名与接口契约 v1.1 §3 / §4.3 / §8.1 逐字一致：

1) 纯结果函数（C 可直接调用，返回 7 键，不含多余字段）：
       retrieve(product_id="P001", damage_types=["裂痕"], signed_days=3)
   → {"path_nodes": [...], "path_rels": [...], "hops": 4, "rule_ids": ["R1"],
      "category_id": "C_MOBILE", "rule_evidence": {...} | None, "error": None | "E02"}

2) state 入参出参（契约 §4.3）：
       graph_retrieve(state) -> state
   只写 path_nodes / path_rels / hops / rule_ids / category_id / rule_evidence / error，
   不改 query / intent / image_result / decision 等他人字段。

口径：
- hops 只允许 3 或 4；节点数 = hops + 1；path_rels 长度 = hops。
- 查不到规则（商品不存在 / 品类无规则 / 缺窗口）→ 四字段空值 + error=E02，不抛异常。
- 规则命中但破损类型未被 Standard 覆盖 → 返回 3 跳窗口路径 + rule_evidence=null，
  error 保持 null（这是“标准未命中”，不是“无规则”，由 C 的 decide 转需人工）。
- 同一输入两次结果一致：按 rule_id、damage_type 排序后取首条。
- rule_evidence 不进路径、不影响 hops（v1.1 §8.1）。
- signed_days 决定路径深度：窗口外（signed_days > 窗口天数）只回 3 跳窗口路径，不取标准；
  窗口内才继续取 Standard 回 4 跳。窗口外的最终结论由 C 用 Rule.outside_window_decision 给出。

CLI：
    python graph/retrieval.py --product-id P001 --damage-types 裂痕
    python graph/retrieval.py --product-id P001 --damage-types 污渍,缺件 --signed-days 3
    python graph/retrieval.py --self-test
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent
QUERY_DIR = ROOT / "queries"
DEFAULT_ENV = ROOT.parent / ".env"

# 与 B-2 映射表、D 的 gold_conditions 逐字一致，严重度从高到低
DAMAGE_PRIORITY = ("缺件", "包装破损", "裂痕", "污渍", "无明显破损")
DAMAGE_TYPES = set(DAMAGE_PRIORITY)
LABELS = {"Product", "Category", "Rule", "Window", "Standard"}
# path_nodes 记录的是访问顺序：4 跳时先 Window 后 Standard，但真实的第 4 条边是
# Rule-[:HasStandard]->Standard（见 query_notes §5），因此关系序列按固定模式校验。
EXPECTED_LABEL_SEQUENCE = {
    3: ["Product", "Category", "Rule", "Window"],
    4: ["Product", "Category", "Rule", "Window", "Standard"],
}
EXPECTED_REL_SEQUENCE = {
    3: ["BelongsTo", "AppliesTo", "HasWindow"],
    4: ["BelongsTo", "AppliesTo", "HasWindow", "HasStandard"],
}

LOGGER = logging.getLogger("graph_retrieval")


class GraphConfigError(RuntimeError):
    """连接配置缺失（不向上游抛，只在 CLI 里转成退出码 2）。"""


def load_env(env_path: Path) -> dict[str, str]:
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
    for key in ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE"):
        if os.getenv(key):
            values[key] = os.environ[key]
    # A2-5：容器内默认服务名；本机开发在 .env 覆盖为 localhost
    values.setdefault("NEO4J_URI", "bolt://neo4j:7687")
    values.setdefault("NEO4J_USER", "neo4j")
    values.setdefault("NEO4J_DATABASE", "neo4j")
    return values


def _open_driver(env: dict[str, str] | None = None, env_path: Path | None = None):
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:  # pragma: no cover - 容器内会先装依赖
        raise GraphConfigError("未安装 neo4j 驱动：pip install -r graph/requirements.txt") from exc
    env = env or load_env(env_path or DEFAULT_ENV)
    password = env.get("NEO4J_PASSWORD", "")
    if not password or password.startswith("change_me"):
        raise GraphConfigError("NEO4J_PASSWORD 未配置：确认仓库根目录的 .env 存在（已随仓库提供演示口令）")
    # notifications_min_severity="OFF"：空库/半灌数时不再刷 UnknownLabel/Property 警告
    try:
        driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password),
                                      notifications_min_severity="OFF")
    except TypeError:  # 老版本驱动不认该参数
        driver = GraphDatabase.driver(env["NEO4J_URI"], auth=(env["NEO4J_USER"], password))
    return driver


def _read_query(name: str) -> str:
    path = QUERY_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"查询文件不存在：{path}")
    return path.read_text(encoding="utf-8")


def _empty(error: str | None = "E02") -> dict:
    """契约空结果：四字段 []/0，category_id 与 rule_evidence 为 null。"""
    return {
        "path_nodes": [],
        "path_rels": [],
        "hops": 0,
        "rule_ids": [],
        "category_id": None,
        "rule_evidence": None,
        "error": error,
    }


def pick_damage_type(damage_types: Iterable[str] | str | None) -> str | None:
    """按 缺件 > 包装破损 > 裂痕 > 污渍 > 无明显破损 取最严重标签；非法标签忽略。"""
    if damage_types is None:
        return None
    if isinstance(damage_types, str):
        damage_types = [part.strip() for part in damage_types.split(",") if part.strip()]
    present = {item for item in damage_types if item in DAMAGE_TYPES}
    for label in DAMAGE_PRIORITY:
        if label in present:
            return label
    return None


def validate_path(row: dict) -> bool:
    """校验四字段与 v1.1 不变量；不合格视为坏结果，由调用方转 E02。"""
    required = ("path_nodes", "path_rels", "hops", "rule_ids")
    if any(key not in row for key in required):
        return False
    if not all(isinstance(row[key], list) for key in ("path_nodes", "path_rels", "rule_ids")):
        return False
    if not all(isinstance(item, str) and item for item in row["path_nodes"] + row["path_rels"] + row["rule_ids"]):
        return False
    hops = row["hops"]
    if type(hops) is not int or hops not in (3, 4):
        return False
    if any(":" not in node for node in row["path_nodes"]):
        return False
    labels = [node.split(":", 1)[0] for node in row["path_nodes"]]
    if any(label not in LABELS for label in labels):
        return False
    if len(row["path_nodes"]) != hops + 1 or len(row["path_rels"]) != hops:
        return False
    if not row["rule_ids"] or row["rule_ids"] != sorted(row["rule_ids"]):
        return False
    # 节点访问顺序与关系序列必须匹配固定模式（防止返回扁平结果或关系错位）
    if labels != EXPECTED_LABEL_SEQUENCE[hops]:
        return False
    if row["path_rels"] != EXPECTED_REL_SEQUENCE[hops]:
        return False
    return True


def _run(session, query: str, **params) -> list[dict]:
    return [record.data() for record in session.run(query, **params)]


def _query_evidence(session, rule_id: str, damage_type: str) -> dict | None:
    rows = _run(session, _read_query("q_evidence.cypher"), rule_id=rule_id, damage_type=damage_type)
    if not rows:
        return None
    row = rows[0]
    evidence = {
        "standard_id": row["standard_id"],
        "damage_type": row["damage_type"],
        "is_non_human": bool(row["is_non_human"]),
        "threshold": row["threshold"],
    }
    return evidence


def retrieve(
    product_id: str | None,
    damage_types: Iterable[str] | str | None = None,
    *,
    category_id: str | None = None,
    signed_days: int | None = None,
    session=None,
    driver=None,
    env: dict[str, str] | None = None,
    env_path: Path | None = None,
) -> dict:
    """A2-1 节点核心逻辑：返回 7 键结果字典（字段名逐字对齐 v1.1）。

    product_id 必填；category_id / signed_days 仅做接口兼容与日志，不改变路径。
    """
    if not isinstance(product_id, str) or not product_id.strip():
        return _empty("E02")
    product_id = product_id.strip()
    if category_id is not None and (not isinstance(category_id, str) or not category_id.strip()):
        category_id = None
    if signed_days is not None and (type(signed_days) is not int or signed_days < 0):
        # signed_days 非法不影响 A 的路径；C 的 decide 会校验 order_info
        LOGGER.warning("忽略非法 signed_days=%r", signed_days)
        signed_days = None

    damage_type = pick_damage_type(damage_types)
    own_driver = False
    try:
        if session is None:
            if driver is None:
                driver = _open_driver(env, env_path)
                own_driver = True
            session = driver.session(database=(env or load_env(env_path or DEFAULT_ENV))["NEO4J_DATABASE"])
    except Exception as exc:
        # 配置/连接失败也不向上游抛；按 E02 降级，具体原因只进日志（口令不落日志）
        LOGGER.error("图谱连接失败，按 E02 降级：%s: %s", exc.__class__.__name__, exc)
        if own_driver and driver is not None:
            driver.close()
        return _empty("E02")

    try:
        # 第 1 步：q_rule_1 取“商品→品类→规则→窗口”，这是所有分支的基线
        base_rows = _run(session, _read_query("q_rule_1.cypher"), product_id=product_id)
        if not base_rows or not validate_path(base_rows[0]):
            LOGGER.info("图谱无匹配规则或返回结构不合法：product_id=%s damage_type=%s", product_id, damage_type)
            return _empty("E02")
        base = base_rows[0]
        rule_id = base["rule_ids"][0]

        # 第 2 步：窗口外只需 3 跳窗口路径；窗口内才继续取 Standard
        window_rows = _run(session, _read_query("q_window.cypher"), rule_id=rule_id)
        window_days = window_rows[0]["days"] if window_rows else None
        outside_window = (
            signed_days is not None
            and type(window_days) is int
            and signed_days > window_days
        )
        if outside_window:
            LOGGER.debug("signed_days=%s > window_days=%s，返回 3 跳窗口路径", signed_days, window_days)
            row = base
        elif damage_type is None:
            # 无可靠破损标签：给 3 跳窗口路径，标准证据为 null
            row = base
        elif signed_days is None:
            # 没有签收天数：用 q_rule_3 取完整链（4 跳命中标准 / 3 跳标准未覆盖）
            rows = _run(
                session,
                _read_query("q_rule_3.cypher"),
                product_id=product_id,
                damage_type=damage_type,
            )
            rows = sorted(rows, key=lambda item: tuple(item.get("rule_ids", [])))
            row = rows[0] if rows else base
        else:
            # 窗口内且已知签收天数：用 q_rule_2 精准取标准；未覆盖则保持 3 跳
            rows = _run(
                session,
                _read_query("q_rule_2.cypher"),
                product_id=product_id,
                damage_type=damage_type,
            )
            rows = sorted(rows, key=lambda item: tuple(item.get("rule_ids", [])))
            row = rows[0] if rows else base

        if not validate_path(row):
            LOGGER.info("图谱返回结构不合法：product_id=%s damage_type=%s", product_id, damage_type)
            return _empty("E02")

        path_nodes = list(row["path_nodes"])
        categories = [node.split(":", 1)[1] for node in path_nodes if node.startswith("Category:")]
        resolved_category = categories[0] if len(categories) == 1 else None
        if resolved_category is None:
            return _empty("E02")
        if category_id and category_id != resolved_category:
            # 以图谱为准；调用方传入的 category_id 与图不一致时记日志，便于排查
            LOGGER.warning(
                "category_id 入参 %s 与图谱返回 %s 不一致，以图谱为准", category_id, resolved_category)

        evidence = None
        standard_nodes = [node for node in path_nodes if node.startswith("Standard:")]
        if standard_nodes and damage_type is not None:
            evidence = _query_evidence(session, row["rule_ids"][0], damage_type)
            # 证据必须与路径中的 Standard 节点一致，否则置空（v1.1 §8.1）
            if evidence and f"Standard:{evidence['standard_id']}" != standard_nodes[-1]:
                LOGGER.warning("rule_evidence 与路径标准节点不一致，置空：%s", evidence)
                evidence = None
        result = {
            "path_nodes": path_nodes,
            "path_rels": list(row["path_rels"]),
            "hops": row["hops"],
            "rule_ids": list(row["rule_ids"]),
            "category_id": resolved_category,
            "rule_evidence": evidence,
            "error": None,
        }
        LOGGER.debug(
            "retrieve ok: product=%s category=%s damage=%s hops=%d rule=%s evidence=%s signed_days=%s",
            product_id, resolved_category, damage_type, result["hops"], result["rule_ids"],
            bool(evidence), signed_days,
        )
        return result
    except Exception as exc:
        # 查询异常同样不外抛；C 的 decide 会按 error 非空转“需人工”
        LOGGER.warning("图谱检索异常，按 E02 降级：%s: %s", exc.__class__.__name__, exc)
        return _empty("E02")
    finally:
        if own_driver:
            session.close()
            driver.close()


def retrieve_path(**kwargs) -> dict:
    """只返回 C 的 `validate_path` 接受的 6 键（不含 error）。

    C 的 validate_path 会把多余键判为不合法；如果直接把 A 的结果喂给它，用本函数。
    `retrieve()` 仍保留 error 键，供编排层写 state["error"]。
    """
    result = retrieve(**kwargs)
    return {key: result[key] for key in
            ("path_nodes", "path_rels", "hops", "rule_ids", "category_id", "rule_evidence")}


def graph_retrieve(state: dict, **kwargs) -> dict:
    """契约 §4.3 的 state 入参出参版本：只写自己负责的字段。"""
    output = dict(state)
    if state.get("error"):
        return output

    image_result = state.get("image_result") or {}
    damage_types = image_result.get("damage_types") if isinstance(image_result, dict) else None
    order_info = state.get("order_info") or {}
    signed_days = order_info.get("signed_days") if isinstance(order_info, dict) else None

    result = retrieve(
        product_id=state.get("product_id"),
        category_id=state.get("category_id"),
        damage_types=damage_types,
        signed_days=signed_days,
        **kwargs,
    )
    output.update(
        {
            "path_nodes": result["path_nodes"],
            "path_rels": result["path_rels"],
            "hops": result["hops"],
            "rule_ids": result["rule_ids"],
            "category_id": result["category_id"],
            "rule_evidence": result["rule_evidence"],
        }
    )
    if result["error"]:
        output["error"] = result["error"]
    return output


# ---------------------------------------------------------------------------
# CLI / 自测
# ---------------------------------------------------------------------------
def _self_test(session) -> int:
    cases = [
        ("P001", ["裂痕"], None, 4, "S_R1_crack", None),      # R1 覆盖裂痕
        ("P001", ["裂痕"], 7, 4, "S_R1_crack", None),         # 第 7 天边界：窗口内 → 4 跳
        ("P001", ["裂痕"], 9, 3, None, None),                 # 窗口外：只到 Window → 3 跳
        ("P002", ["缺件"], None, 4, "S_R1_missing", None),    # R1 覆盖缺件
        ("P001", ["污渍"], None, 4, "S_R1_stain", None),      # R1 覆盖污渍（人为）
        ("P003", ["裂痕"], None, 3, None, None),              # 家电 R2 未定义裂痕标准 → 3 跳
        ("P007", ["裂痕"], None, 0, None, "E02"),             # C_DIGITAL 无规则
    ]
    failures = []
    for product_id, labels, signed, hops, standard_id, error in cases:
        result = retrieve(product_id=product_id, damage_types=labels, signed_days=signed, session=session)
        ok = (
            result["hops"] == hops
            and result["error"] == error
            and (result["rule_evidence"] or {}).get("standard_id") == standard_id
        )
        print(
            f"[{'PASS' if ok else 'FAIL'}] {product_id} {labels} signed_days={signed} → hops={result['hops']} "
            f"rule_ids={result['rule_ids']} evidence={(result['rule_evidence'] or {}).get('standard_id')} "
            f"error={result['error']}"
        )
        if not ok:
            failures.append((product_id, labels, result))

    # 多标签取最严重：污渍 + 缺件 → 缺件
    multi = retrieve(product_id="P001", damage_types=["污渍", "缺件"], session=session)
    ok = multi["hops"] == 4 and (multi["rule_evidence"] or {}).get("damage_type") == "缺件"
    print(f"[{'PASS' if ok else 'FAIL'}] 多标签 [污渍, 缺件] → {multi['rule_evidence']}")
    if not ok:
        failures.append(("P001", ["污渍", "缺件"], multi))

    # 确定性：同一输入两次完全一致
    first = retrieve(product_id="P001", damage_types=["裂痕"], session=session)
    second = retrieve(product_id="P001", damage_types=["裂痕"], session=session)
    ok = first == second
    print(f"[{'PASS' if ok else 'FAIL'}] 同一输入两次结果一致")
    if not ok:
        failures.append(("P001", "determinism", (first, second)))

    # state 版本只写自己的字段
    state = {
        "task_id": "selftest", "query": "屏幕裂痕", "product_id": "P001",
        "intent": "售后退换", "image_result": {"damage_types": ["裂痕"]},
        "order_info": {"signed_days": 3}, "decision": "不应被改",
    }
    out = graph_retrieve(state, session=session)
    ok = (
        out["hops"] == 4
        and out["decision"] == "不应被改"
        and out["intent"] == "售后退换"
        and out["query"] == "屏幕裂痕"
    )
    print(f"[{'PASS' if ok else 'FAIL'}] state 入参出参只写自身字段")
    if not ok:
        failures.append(("state", "", out))

    total = len(cases) + 3  # 基础用例 + 多标签 + 确定性 + state 版本
    print(f"\n自测汇总：{total - len(failures)}/{total} 通过")
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="A2-1 图谱检索节点：四字段路径 + rule_evidence，查不到规则返回 E02。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：python graph/retrieval.py --product-id P001 --damage-types 裂痕",
    )
    parser.add_argument("--product-id", help="商品 ID，如 P001")
    parser.add_argument("--category-id", help="品类 ID（可选，仅做一致性校验）")
    parser.add_argument("--damage-types", default="", help="破损标签，逗号分隔，如 裂痕,缺件；缺省按 3 跳窗口路径返回")
    parser.add_argument("--signed-days", type=int, default=None, help="签收天数（接口兼容入参，A 侧不参与路径选择）")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV), help=".env 路径")
    parser.add_argument("--self-test", action="store_true", help="跑内置用例（需要可连的 Neo4j）")
    parser.add_argument("--verbose", action="store_true", help="打开 debug 日志")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)-7s %(message)s")
    env = load_env(Path(args.env_file))
    if args.self_test:
        driver = _open_driver(env)
        try:
            with driver.session(database=env["NEO4J_DATABASE"]) as session:
                return _self_test(session)
        finally:
            driver.close()
    if not args.product_id:
        parser.error("缺少 --product-id（或使用 --self-test）")
    try:
        result = retrieve(
            product_id=args.product_id,
            category_id=args.category_id,
            damage_types=args.damage_types,
            signed_days=args.signed_days,
            env=env,
        )
    except GraphConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # 连接类错误不抛 traceback
        print(f"检索失败：{exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["error"] is None else 0  # E02 是合法业务结果，退出码仍为 0


if __name__ == "__main__":
    sys.exit(main())
