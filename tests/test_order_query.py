"""Order contract checks using the actual A CSV adapter, not a mocked response."""
import csv
import json
from copy import deepcopy
from datetime import date

import pytest
from orchestrator.nodes.order_query import order_query_with_tools
from orchestrator.tools.factory import W2_SEED, a_order_tool
from orchestrator.tools.contracts import ToolSet

AS_OF = "2026-11-28"
FIELDS = {"order_id", "product_id", "pay_time", "signed_days", "status"}


@pytest.fixture
def tools():
    order = a_order_tool(W2_SEED / "orders.csv", W2_SEED / "products.csv", AS_OF)
    return ToolSet(None, order, None, "order-only")


@pytest.mark.parametrize("oid,pid,error", [
    ("O20261125001", "P001", None),
    ("O_NOT_FOUND", "P001", "E03"),
    ("O20261125001", "P002", "E03"),
    ("O20261125001，订单号 O20261128006", "P001", "E03"),
    ("O20261125001", None, "E02"),
], ids=["valid", "not-found", "product-mismatch", "ambiguous", "missing-product"])
def test_order_contract(tools, oid, pid, error):
    state = {"query": "订单号 " + oid, "product_id": pid, "decision": "需人工"}
    before = deepcopy(state)
    result = order_query_with_tools(state, tools)
    print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
    assert state == before
    assert set(result) <= {"order_info", "error"}
    assert result.get("error") == error
    if error:
        assert "order_info" in result and result["order_info"] is None
        return
    fact = result["order_info"]
    assert set(fact) == FIELDS
    with (W2_SEED / "orders.csv").open(encoding="utf-8-sig", newline="") as f:
        original = next(row for row in csv.DictReader(f) if row["order_id"] == oid)
    assert fact == {"order_id": oid, "product_id": pid,
                    "pay_time": original["pay_time"], "status": original["status"],
                    "signed_days": (date.fromisoformat(AS_OF) - date.fromisoformat(original["signed_date"])).days}
    assert type(fact["signed_days"]) is int
    assert all(type(fact[k]) is str for k in FIELDS - {"signed_days"})
