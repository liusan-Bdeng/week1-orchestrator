
"""C-1 订单查询节点：查询订单事实并验证商品一致性。"""

import re
import csv
import logging
import json
from pathlib import Path
from copy import deepcopy

from common.error_codes import E02, E03
from datetime import date, datetime

ORDER_FIELDS = ("order_id", "product_id", "pay_time", "signed_days", "status")

def valid_order_info(order):
    if not isinstance(order, dict) or set(order) != set(ORDER_FIELDS):
        return False
    if not all(isinstance(order[k], str) and order[k].strip() for k in ("order_id", "product_id", "status")):
        return False
    if type(order["signed_days"]) is not int or order["signed_days"] < 0:
        return False
    pay = order["pay_time"]
    if not isinstance(pay, str) or not pay.strip(): return False
    try:
        if datetime.fromisoformat(pay.replace("Z", "+00:00")).tzinfo is None: return False
    except ValueError: return False
    return True


logger = logging.getLogger(__name__)

# 从用户原始文本中提取订单号
ORDER_ID_PATTERN = re.compile(
    r"(?:订单(?:编号|号)?|order[_\s]*id)"
    r"\s*[:：#]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9_-]*)",
    re.IGNORECASE
)

def empty_order(error=E03):
    """返回统一的订单查询失败结果。"""
    return {
        "order_info": None,
        "error": error
    }

def order_query(state: dict, *, tools=None) -> dict:
    """符合 interface_v1.md 的公开节点入口。"""
    from ..tools.factory import public_node
    return public_node(state, order_query_with_tools, tools, kind="order")

def order_query_with_tools(state: dict, tools=None) -> dict:
    """
    订单查询节点内部实现，支持工具依赖注入。

    输入：
        query：用户原始文本
        product_id：前置节点确定的商品 ID
        category_id：图谱检索返回的品类 ID

    输出：
        order_info：订单事实

    异常：
        缺少商品 ID：E02
        订单不存在或订单事实无效：E03

    约束：
        不修改 query；
        不覆盖 product_id、category_id；
        不写入 decision；
        保留上游错误码。
    """

    # 1. 保留上游节点错误
    if state.get("error"):
        return {}

    # 2. 检查前置节点是否提供商品 ID
    product_id = state.get("product_id")

    if not isinstance(product_id, str) or not product_id.strip():
        return empty_order(E02)

    # 3. 获取用户原始诉求
    query = state.get("query")

    if not isinstance(query, str) or not query.strip():
        return empty_order()

    # 4. 从 query 中提取唯一订单号
    order_ids = set(
        ORDER_ID_PATTERN.findall(query)
    )

    if len(order_ids) > 1:
        logger.warning("订单号不唯一")
        return empty_order()

    order_id = next(iter(order_ids), None)
    if order_id is None:
        order_id = getattr(tools, 'request_order_id', None)

    # 5. 调用订单查询工具
    try:
        if tools is None:
            raise RuntimeError("缺少显式工具依赖；请使用公开节点入口")

        order = tools.lookup_order(order_id or product_id)

    except Exception as exc:
        logger.warning(
            "订单查询工具异常：%s",
            type(exc).__name__
        )
        return empty_order()

    # 6. 检查订单是否存在
    if not isinstance(order, dict):
        return empty_order()

    # 7. 检查返回的订单号是否一致
    if order_id is not None and order.get("order_id") != order_id:
        return empty_order()

    # 8. 检查订单商品 ID 是否与图谱商品一致
    if order.get("product_id") != product_id:
        logger.warning("订单商品与检索商品不一致")
        return empty_order()

    # 9. 检查订单品类字段
    order_category = order.get("category_id")

    if (
        order_category is not None and (not isinstance(order_category, str)
        or not order_category.strip())
    ):
        return empty_order()

    graph_category = state.get("category_id")

    if (
        graph_category is not None and order_category is not None
        and order_category != graph_category
    ):
        logger.warning("订单品类与图谱品类不一致")
        return empty_order()

    # 10. 检查签收天数是否合法
    signed_days = order.get("signed_days")

    if type(signed_days) is not int or signed_days < 0:
        logger.warning("订单签收天数缺失或非法")
        return empty_order()

    # 11. v1.1 五字段投影；缺付款时间整笔事实无效（不伪造）。
    normalized = {key: order.get(key) for key in ORDER_FIELDS}
    if not valid_order_info(normalized):
        return empty_order()
    return {"order_info": normalized}


class JsonOrderTool:
    def __init__(self, path):
        self.orders = json.loads(Path(path).read_text(encoding='utf-8'))

    def __call__(self, order_id):
        row=self.orders.get(order_id)
        if row is None:
            matches=[r for r in self.orders.values() if r.get("product_id")==order_id]
            row=matches[0] if len(matches)==1 else None
        return deepcopy(row)


def _read_order_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _index_order_rows(rows, key):
    result = {}
    for row in rows:
        value = row[key]
        if not value or value in result:
            raise ValueError(f'空或重复 ID: {key}')
        result[value] = row
    return result


class ASeedOrderTool:
    """Adapt A CSV to C2-2 order facts; missing pay_time is rejected by the order node."""
    def __init__(self, orders, products, as_of):
        self.orders = _index_order_rows(_read_order_rows(orders), 'order_id')
        self.products = _index_order_rows(_read_order_rows(products), 'product_id')
        self.as_of = date.fromisoformat(as_of)

    def resolve_product(self, order_id):
        row = self.orders.get(order_id)
        return row['product_id'] if row and row['product_id'] in self.products else None

    def __call__(self, order_id):
        row = self.orders.get(order_id)
        if row is None:
            matches=[r for r in self.orders.values() if r['product_id']==order_id]
            row=matches[0] if len(matches)==1 else None
        if not row or row['status'] != '已签收':
            return None
        product = self.products.get(row['product_id'])
        if not product:
            return None
        days = (self.as_of - date.fromisoformat(row['signed_date'])).days
        if days < 0:
            return None
        return {'order_id':row['order_id'], 'product_id':row['product_id'],
                'pay_time':row.get('pay_time') or None, 'signed_days':days, 'status':row['status']}
