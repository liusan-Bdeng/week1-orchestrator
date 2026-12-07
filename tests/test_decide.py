"""Rule selector mutation tests, source screening and strict-node diagnostics."""
import ast
import csv
import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from orchestrator.nodes.decide import select_rule_decision, decide_with_tools
from orchestrator.nodes.graph_retrieve import graph_retrieve_with_tools
from orchestrator.nodes.order_query import order_query_with_tools
from orchestrator.state import initial_state
from orchestrator.tools.factory import real_tools, W2_SEED
from orchestrator.preflight import inspect_inputs

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-11-28"
VALUES = ("可退换", "不可退换", "需人工")
SCENARIOS = [
    ("normal", "decision", True, True, True),
    ("outside", "outside_window_decision", False, True, True),
    ("threshold", "unmatched_decision", True, False, True),
    ("human", "unmatched_decision", True, True, False),
]
with (W2_SEED / "rules.csv").open(encoding="utf-8-sig", newline="") as f:
    RULES = list(csv.DictReader(f))


def test_rule_source_not_empty():
    assert RULES, "rules.csv 没有规则"
    assert len({r["rule_id"] for r in RULES}) == len(RULES)
    assert all(r["decision"] in VALUES and r["outside_window_decision"] in VALUES for r in RULES)


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r["rule_id"])
@pytest.mark.parametrize("scenario,field,window_ok,threshold_ok,non_human", SCENARIOS,
                         ids=["normal", "outside", "threshold", "human"])
@pytest.mark.parametrize("value", VALUES, ids=["allow", "deny", "manual"])
def test_rule_driven_decision(rule, scenario, field, window_ok, threshold_ok, non_human, value):
    # Test input only: never modify CSV or replace a tool's returned value.
    test_rule = deepcopy(rule)
    test_rule[field] = value
    result = select_rule_decision(test_rule, window_ok=window_ok,
                                  threshold_ok=threshold_ok, non_human=non_human)
    print(f"\n规则: {rule['rule_id']} | 场景: {scenario} | 字段: {field}\n输入: {value}\n实际: {result}")
    assert result == value


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r["rule_id"])
def test_original_rule(rule):
    assert select_rule_decision(rule, window_ok=True, threshold_ok=True, non_human=True) == rule["decision"]
    assert select_rule_decision(rule, window_ok=False, threshold_ok=False, non_human=False) == rule["outside_window_decision"]


def test_targeted_hardcoding_screen():
    """Targeted AST screen only; not proof of absence of every possible hardcode."""
    violations = []
    for name in ("decide.py", "a_decision.py"):
        path = ROOT / "orchestrator/nodes" / name
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Return):
                returned = node.value
                candidates = [returned]
                if isinstance(returned, ast.Dict):
                    candidates += [v for k, v in zip(returned.keys, returned.values)
                                   if isinstance(k, ast.Constant) and k.value == "decision"]
                if any(isinstance(v, ast.Constant) and v.value in ("可退换", "不可退换") for v in candidates):
                    violations.append(f"{name}:{node.lineno}: fixed allow/deny return")
            if isinstance(node, ast.If):
                import re
                for value in ast.walk(node.test):
                    if isinstance(value, ast.Constant) and isinstance(value.value, str) and re.fullmatch(r"(?:R\d+|P\d{3})", value.value):
                        violations.append(f"{name}:{node.lineno}: fixed rule/product ID in condition")
            if isinstance(node, ast.Compare):
                names = {v.id for v in ast.walk(node) if isinstance(v, ast.Name)}
                if names & {"signed_days", "window_days", "days", "severity"}:
                    # Zero and the severity scale 1..3 are input validation, not policy windows.
                    if any(isinstance(v, ast.Constant) and type(v.value) is int and v.value > 3
                           for v in ast.walk(node)):
                        violations.append(f"{name}:{node.lineno}: numeric policy comparison")
    assert not violations, "\n".join(violations)


def test_strict_decide_with_neo4j_evidence():
    """Real Neo4j, explicit node test input (not a visual tool response)."""
    if os.getenv('RUN_NEO4J_TESTS') != '1':
        pytest.skip('未启用真实 Neo4j 联调；设置 RUN_NEO4J_TESTS=1 后运行')
    tools, driver = real_tools(as_of=AS_OF, orders=W2_SEED/'orders.csv',
                              products=W2_SEED/'products.csv', window_aware=True)
    try:
        graph = tools.retrieve_policy
        base = graph(product_id='P001', signed_days=6)
        assert base.meta['source'] == 'neo4j-a3' and not base.meta['query_failed']
        assert base.path['hops'] == 3 and base.path['rule_evidence'] is None
        print('\n[REAL Neo4j, no visual label]\n' + json.dumps(base.meta, ensure_ascii=False, indent=2))
        # Read the three real database rules, compare with the submitted CSV policy,
        # and exercise the selector under explicitly stipulated conditions.
        with (W2_SEED/'products.csv').open(encoding='utf-8-sig', newline='') as f:
            products=list(csv.DictReader(f))
        for expected in RULES:
            product=next(x for x in products if x['category_id']==expected['category_id'])
            retrieved=graph(product_id=product['product_id'])
            assert retrieved.meta['source']=='neo4j-a3' and not retrieved.meta['query_failed']
            path={k:retrieved.path[k] for k in ('path_nodes','path_rels','hops','rule_ids')}
            assert path['rule_ids']==[expected['rule_id']] and path['hops']==3
            detail=graph.lookup_rule_details(product_id=product['product_id'],path=path)
            assert detail['evidence_source']=='neo4j-a-schema'
            rule=next(n['properties'] for n in detail['path_nodes'] if n['label']=='Rule')
            assert rule['decision']==expected['decision']
            assert rule['outside_window_decision']==expected['outside_window_decision']
            selected=select_rule_decision(rule,window_ok=True,threshold_ok=True,non_human=True)
            assert selected==expected['decision']
            print(f"真实 Neo4j 规则 {expected['rule_id']}: {selected}（选择器条件为显式测试输入）")
        # Independent A-3 query with a manually supplied search parameter, not a model output.
        r = graph(product_id='P001', damage_type='裂痕', signed_days=6)
        assert r.meta['source'] == 'neo4j-a3' and r.meta['executed'] and not r.meta['query_failed']
        print('\n[REAL Neo4j, explicit query condition]\n' + json.dumps(r.meta, ensure_ascii=False, indent=2))
        state = initial_state('pytest_strict', '订单号 O20261125001，申请退换', None)
        state.update(intent='售后退换', product_id='P001',
                     image_result={'damage_types':['裂痕'], 'severity':2})
        state.update(graph_retrieve_with_tools(state, tools))
        assert state['error'] is None and state['rule_ids'] == ['R1'] and state['hops'] == 4
        assert state['rule_evidence'] and state['rule_evidence']['damage_type'] == '裂痕'
        state.update(order_query_with_tools(state, tools))
        assert state['order_info']['order_id'] == 'O20261125001'
        before = deepcopy(state)
        result = decide_with_tools(state, tools)
        print('\n[REAL Neo4j + manual node input, not an inference or Gold test]\n' + json.dumps(result, ensure_ascii=False, indent=2))
        assert state == before and set(result) <= {'decision','reason','error'}
        assert result['decision'] == '需人工' and result.get('error') is None
        assert '文字阈值' in result['reason'], '不接受图谱详情查询失败导致的假通过'
    finally:
        driver.close()


def test_formal_gold():
    """No score when formal inputs are missing; use real-cache evaluator when ready."""
    tasks = ROOT / "eval/tasks.json"
    cache = ROOT / "vision/cache/labels.json"
    report = inspect_inputs(tasks, W2_SEED / "orders.csv", cache, as_of=AS_OF)
    print(f"\n[FORMAL] images={report['images_present']}/{report['task_count']} "
          f"orders={report['order_ready']}/{report['task_count']} cache={report['cache_ready']}/{report['task_count']}")
    assert not report["schema_errors"], report["schema_errors"]
    if not report["ready"]:
        pytest.skip("BLOCKED_INPUTS: 正式图片/订单/真实缓存或口径不足；Gold 未验证")
    out = ROOT / "logs/manual/formal_eval"
    proc = subprocess.run([sys.executable, "-X", "utf8", "-m", "orchestrator.evaluate",
                           "--tasks", str(tasks), "--as-of", AS_OF, "--cache", str(cache), "--out", str(out)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    print(proc.stdout)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["task_count"] == summary["scoreable_count"] == summary["answer_match"] == 20
