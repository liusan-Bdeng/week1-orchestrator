"""One command: run all six independent suites and save a JUnit XML report.
Usage from project root: python -X utf8 tests/test_all.py
"""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUITES = ["test_intent_route.py", "test_order_query.py", "test_decide.py",
          "test_trace.py", "test_replay.py", "test_mock.py"]


def main():
    out = ROOT / "logs/manual"
    out.mkdir(parents=True, exist_ok=True)
    report = out / "pytest_report.xml"
    # Avoid leaving a stale report if pytest cannot even start.
    if report.exists():
        report.unlink()
    env = dict(os.environ, PYTHONUTF8="1")
    command = [sys.executable, "-X", "utf8", "-m", "pytest", "-v", "-s", "-ra", "--tb=short",
               "--junitxml", str(report), *[str(ROOT / "tests" / s) for s in SUITES]]
    print("Independent acceptance: six suites; no local_acceptance import.", flush=True)
    print("E01/E04 轨迹为异常路径；RUN_NEO4J_TESTS=1 启用真实图谱；Gold 缺输入时 SKIPPED；严格 Mock 发现问题时 FAILED。", flush=True)
    code = subprocess.call(command, cwd=ROOT, env=env)
    print(f"pytest exit code: {code}\nReport: {report}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
