"""Fresh genuine LangGraph traces: missing image E01 / readable image, disabled model E04."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "logs/manual"
NODES = ["image_understand", "intent_route", "graph_retrieve", "order_query", "decide"]


def run_fresh_trace(trace_path, image, expected_error="E01"):
    # Do not silently switch to offline diagnostics if LangGraph is missing.
    pytest.importorskip("langgraph.graph", reason="缺 LangGraph，真实编排验收未执行")
    assert image.exists() == (expected_error == "E04")
    task_id = "pytest_missing" if expected_error == "E01" else "pytest_vision_unavailable"
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.write_text("", encoding="utf-8")
    assert trace_path.stat().st_size == 0
    print(f"\n[1] 清空 {trace_path.name}: 0 bytes")
    proc = subprocess.run([sys.executable, "-X", "utf8", "-m", "orchestrator.demo_e2e",
                           "--mode", "vision-unavailable", "--snapshot", "week2", "--as-of", "2026-11-28",
                           "--image", str(image), "--query", "订单号 O20261125001，申请退换",
                           "--task-id", task_id, "--trace", str(trace_path)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=90)
    print("[2] 五节点编排\n" + proc.stdout)
    if proc.stderr:
        print(proc.stderr)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "engine: LangGraph;" in proc.stdout, "未使用真实 LangGraph"
    lines = trace_path.read_text(encoding="utf-8").splitlines()
    assert all(line.strip() for line in lines), "轨迹含空行"
    rows = [json.loads(line) for line in lines]
    print("[3] 原始轨迹检查")
    for row in rows:
        print(row["seq"], row["node"], row["status"], "skipped=", row["skipped"])
    assert len(rows) == 5
    assert all(type(row["seq"]) is int for row in rows)
    assert [row["seq"] for row in rows] == [1, 2, 3, 4, 5]
    assert [row["node"] for row in rows] == NODES
    run_ids = {row["run_id"] for row in rows}
    assert len(run_ids) == 1 and all(isinstance(r, str) and r.strip() for r in run_ids)
    assert {row["task_id"] for row in rows} == {task_id}
    assert all(row["error"] == expected_error for row in rows)
    assert [row["skipped"] for row in rows] == [False, False, True, True, False]
    assert rows[-1]["output_digest"]["decision"] == "需人工"
    assert rows[0]["output_digest"]["image_result"] is None
    assert not any(c.get("tool") == "retrieve_policy" for row in rows for c in row["tool_calls"])
    print(f"[PASS] 1次运行，5条新轨迹，seq 1..5，节点顺序正确；{expected_error} 异常路径")
    return rows


def test_trace_fresh_and_continuous(tmp_path):
    run_fresh_trace(MANUAL / "trace.jsonl", tmp_path / "missing.png")



def test_readable_image_vision_disabled(tmp_path):
    # Generated readable file only exercises the real PIL input check. No labels or predictions.
    from PIL import Image
    image = tmp_path / 'readable.png'
    Image.new('RGB', (16, 16), 'white').save(image)
    run_fresh_trace(MANUAL / 'vision_unavailable_trace.jsonl', image, 'E04')
