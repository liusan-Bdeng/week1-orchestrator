"""Strict source audit: report non-order mock/simulated graph definitions honestly."""
import ast
from pathlib import Path

import pytest
from orchestrator.nodes.order_query import JsonOrderTool
from orchestrator.tools.vision_tool import load_recognizer
from vision.damage_detector import recognize

ROOT = Path(__file__).resolve().parents[1]


def test_order_mock_location():
    assert JsonOrderTool.__module__ == "orchestrator.nodes.order_query"


def test_visual_mock_rejected():
    with pytest.raises(ValueError):
        load_recognizer(live=False)
    with pytest.raises(ValueError):
        recognize(provider="mock")


def test_strict_non_order_mock_audit():
    """Known diagnostic doubles count as violations under the strict user rule.
    Exclude testing files and replay's recorded-call mechanism (required for replay).
    Name/AST screening is not a complete semantic proof of absence of mock returns.
    """
    violations = []
    known = {"CsvSession", "ASeedGraphTool", "NativeWeek2SeedTool", "JsonOrderTool"}
    for folder in ("orchestrator", "vision", "graph", "api", "common"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            if "tests" in path.relative_to(ROOT).parts or path.name.startswith("test_"):
                continue
            if relative in {"orchestrator/replay.py", "orchestrator/nodes/order_query.py"}:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=relative)
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    lower = node.name.lower().lstrip("_")
                    if node.name in known or lower.startswith(("mock", "fake", "simulate")):
                        violations.append(f"{relative}:{node.lineno}: {node.name}")
    print("\n严格 Mock 审查（不含订单文件、测试及专用重放）")
    print("\n".join(violations) if violations else "未发现已知模拟实现定义")
    assert not violations, "非订单模拟实现仍存在（CSV 诊断不等于真实 Neo4j）：\n" + "\n".join(violations)



def test_disabled_vision_has_no_success_result(monkeypatch, tmp_path):
    from PIL import Image
    from orchestrator.nodes.image_understand import image_understand_with_tools
    from orchestrator.tools.factory import unavailable_vision_tools, W2_SEED
    from orchestrator.tools.vision_tool import configured_recognizer, vision_unavailable
    monkeypatch.setenv('VISION_PROVIDER','disabled')
    assert configured_recognizer() is vision_unavailable
    tools=unavailable_vision_tools(as_of='2026-11-28',seed_dir=W2_SEED)
    assert tools.retrieve_policy is None
    path=tmp_path/'readable.png'
    Image.new('RGB',(16,16),'white').save(path)
    result=image_understand_with_tools({'image_path':str(path)},tools)
    assert result=={'image_result':None,'error':'E04'}
