"""Regression suite using actual A CSV data, explicit inputs, and genuine failures."""
import pytest
from typing import get_args
from orchestrator.local_acceptance import route_checks, order_checks, selector_checks, trace_checks, DATE
from orchestrator.tools.factory import unavailable_vision_tools, W2_SEED, ROOT
from orchestrator.tools.vision_tool import load_recognizer
from orchestrator.preflight import inspect_inputs
from orchestrator.nodes.order_query import JsonOrderTool
from orchestrator.state import Intent, initial_state
from orchestrator.graph import offline_invoke
from vision.damage_detector import recognize

@pytest.fixture
def tools(): return unavailable_vision_tools(as_of=DATE,seed_dir=W2_SEED)

def test_intent(): assert len(route_checks())==14

def test_order(tools): assert len(order_checks(tools))==5

def test_rule_selector(): assert len(selector_checks())==3

def test_error_path_replay(tools,tmp_path): assert len(trace_checks(tools,tmp_path,True))==3

def test_langgraph_error_path_replay(tools,tmp_path):
    pytest.importorskip('langgraph.graph')
    assert len(trace_checks(tools,tmp_path,False))==3

def test_no_implicit_tools():
    with pytest.raises(ValueError): offline_invoke(initial_state('t','退货'))

def test_reject_vision_mock_provider():
    with pytest.raises(ValueError): load_recognizer(live=False)
    with pytest.raises(ValueError): recognize(provider='mock')

def test_reject_unapproved_policy():
    with pytest.raises(ValueError): unavailable_vision_tools(as_of=DATE,seed_dir=W2_SEED,a_demo_policy=True)
    with pytest.raises(ValueError): unavailable_vision_tools(as_of=DATE,seed_dir=W2_SEED,a_window_first=True)

def test_missing_picture_real_b(tmp_path):
    r=recognize(tmp_path/'missing.png',provider='ark')
    assert r['error']=='E01'

def test_order_fixture_location(): assert JsonOrderTool.__module__=='orchestrator.nodes.order_query'
