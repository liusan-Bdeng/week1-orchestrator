"""Independent v1.1 intent contract checks; no local_acceptance import."""
from copy import deepcopy
from typing import get_args

import pytest
from orchestrator.state import Intent
from orchestrator.nodes.intent_route import intent_route_delta


def test_three_value_enum():
    assert get_args(Intent) == ("售后退换", "售后咨询", "其他")


@pytest.mark.parametrize("query,expected,error", [
    ("商品编号 P001，我想退货", "售后退换", None),
    ("我要换货", "售后退换", None),
    ("保修政策是什么", "售后咨询", None),
    ("手机维修怎么处理", "售后咨询", None),
    ("今天天气如何", "其他", None),
    ("@#$%^", "其他", None), ("123456", "其他", None),
    ("\x00", "其他", None), (None, "其他", None),
    (123, "其他", None), ([], "其他", None), ({}, "其他", None),
    ("", "其他", "E02"), ("   ", "其他", "E02"),
], ids=["return", "exchange", "warranty", "repair", "other", "symbols",
        "digits", "control", "none", "int", "list", "dict", "empty", "blank"])
def test_route_and_field_isolation(query, expected, error):
    state = {"query": query, "decision": "不可退换", "rule_ids": ["sentinel"], "error": None}
    before = deepcopy(state)
    result = intent_route_delta(state)
    print(f"\nquery: {query!r}\n实际返回: {result}")
    assert state == before, "原始 State 被修改"
    assert set(result) <= {"intent", "product_id", "error"}, "越权写入字段"
    assert result["intent"] == expected
    assert result.get("error") == error  # 空白 query 按 v1.1 写 E02，不抛异常
    if query == "商品编号 P001，我想退货":
        assert result["product_id"] == "P001"
