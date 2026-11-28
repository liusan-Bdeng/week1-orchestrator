
"""C-1 订单查询节点：查询订单事实并验证商品一致性。"""

import re
import logging

from common.error_codes import E02, E03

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

def order_query(state: dict) -> dict:
    """符合 interface_v1.md 的公开节点入口。"""
    return {**state, **order_query_with_tools(state)}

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

    if len(order_ids) != 1:
        logger.warning("缺少唯一有效的订单号")
        return empty_order()

    order_id = next(iter(order_ids))

    # 5. 调用订单查询工具
    try:
        if tools is None:
            from ..tools.factory import mock_tools
            tools = mock_tools()

        order = tools.lookup_order(order_id)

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
    if order.get("order_id") != order_id:
        return empty_order()

    # 8. 检查订单商品 ID 是否与图谱商品一致
    if order.get("product_id") != product_id:
        logger.warning("订单商品与检索商品不一致")
        return empty_order()

    # 9. 检查订单品类字段
    order_category = order.get("category_id")

    if (
        not isinstance(order_category, str)
        or not order_category.strip()
    ):
        return empty_order()

    graph_category = state.get("category_id")

    if (
        graph_category is not None
        and order_category != graph_category
    ):
        logger.warning("订单品类与图谱品类不一致")
        return empty_order()

    # 10. 检查签收天数是否合法
    signed_days = order.get("signed_days")

    if type(signed_days) is not int or signed_days < 0:
        logger.warning("订单签收天数缺失或非法")
        return empty_order()

    # 11. 只更新本节点负责的字段
    return {
        "order_info": order
    }