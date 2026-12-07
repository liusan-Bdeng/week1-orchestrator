"""Run an independent fresh trace, then compare both captured-tool replays."""
import json
import re
import subprocess
import sys
import pytest
from PIL import Image

from test_trace import ROOT, MANUAL, run_fresh_trace


@pytest.mark.parametrize("expected_error", ["E01", "E04"])
def test_double_replay(tmp_path, expected_error):
    # Separate trace from test_trace.py so either module runs alone.
    suffix = "" if expected_error == "E01" else "_e04"
    trace = MANUAL / f"replay_trace{suffix}.jsonl"
    out = MANUAL / f"replay_results{suffix}.json"
    image = tmp_path / "image.png"
    if expected_error == "E04":
        Image.new("RGB", (16, 16), "white").save(image)
    rows = run_fresh_trace(trace, image, expected_error)
    out.write_text("", encoding="utf-8")
    proc = subprocess.run([sys.executable, "-X", "utf8", "-m", "orchestrator.replay",
                           "--trace", str(trace), "--out", str(out)], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=90)
    print("\n" + proc.stdout)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    result = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(result, list) and len(result) == 1
    entry = result[0]
    assert entry["run_id"] == rows[0]["run_id"] and entry["task_id"] == rows[0]["task_id"]
    assert entry["seq"] == [1, 2, 3, 4, 5] and entry["status"] == "PASS"
    first, second = entry["replay_1_sha256"], entry["replay_2_sha256"]
    assert all(isinstance(h, str) and re.fullmatch(r"[a-f0-9]{64}", h) for h in (first, second))
    print(f"第一次重放: {first}\n第二次重放: {second}")
    assert first == second
    assert entry["decision"] == "需人工"
