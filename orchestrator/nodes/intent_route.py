
"""C-1 意图路由节点：识别售后意图并提取商品 ID 候选。"""

import re
from common.error_codes import E02


# C2-1：v1.1 §8.3 定稿三值。
RETURN_INTENT = "售后退换"
CONSULT_INTENT = "售后咨询"
OTHER_INTENT = "其他"


# 商品 ID 提取规则
PRODUCT_ID_PATTERN = re.compile(
    r"(?:商品(?:编号|编码|ID)|product[_\s]*id)"
    r"\s*[:：#]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9_-]*)",
    re.IGNORECASE
)


def intent_route(state: dict, *, tools=None) -> dict:
    """Public full-state node; only route-owned fields are changed."""
    from ..tools.factory import public_node
    return public_node(state, intent_route_delta, tools, kind="intent")


def intent_route_delta(state: dict, tools=None) -> dict:
    """
    意图路由节点。

    输入：
        query: 用户原始诉求
        image_result: 可选视觉识别结果

    输出：
        intent: 售后意图
        product_id: 可解析的商品 ID 候选
        error: query 为空时返回 E02

    约束：
        不修改 query；
        不写入 decision、rule_ids；
        不编造商品 ID。
    """

    # 1. 保留上游错误，不覆盖错误码
    if state.get("error"):
        return {} if state.get("intent") else {"intent": OTHER_INTENT}

    # 2. 获取并校验用户诉求
    query = state.get("query")

    if not isinstance(query, str):
        return {"intent": OTHER_INTENT}
    if not query.strip():
        return {
            "intent": OTHER_INTENT,
            "error": E02
        }

    # 3. 根据关键词识别用户意图
    return_keywords = (
        "退换",
        "退货",
        "换货",
        "退款",
        "能退",
        "可以退",
        "能不能退",
        "申请退",
        "申请换"
    )

    consult_keywords = (
        "售后",
        "保修",
        "维修",
        "政策",
        "规则",
        "破损",
        "质保",
        "怎么处理",
        "如何处理"
    )

    if any(word in query for word in return_keywords):
        intent = RETURN_INTENT

    elif any(word in query for word in consult_keywords):
        intent = CONSULT_INTENT

    else:
        intent = OTHER_INTENT

    # 4. 初始化节点输出
    result = {
        "intent": intent
    }

    # 5. 从原始文本提取商品 ID 候选
    product_ids = set(
        PRODUCT_ID_PATTERN.findall(query)
    ) | set(re.findall(r"(?<![A-Za-z0-9_-])P[0-9]{3}(?![A-Za-z0-9_-])", query, flags=re.I))
    product_ids = {p.upper() for p in product_ids}

    # 6. 仅在商品 ID 唯一明确时写入
    if len(product_ids) == 1:
        result["product_id"] = next(iter(product_ids))

    elif len(product_ids) > 1:
        result["product_id"] = None

    # A seed order index supplies only product identity, not signed_days.
    # Full order facts still execute in the fourth node.
    elif not state.get("product_id") and tools is not None and callable(tools.resolve_product):
        from .order_query import ORDER_ID_PATTERN
        order_ids = set(ORDER_ID_PATTERN.findall(query))
        request_order_id = getattr(tools, 'request_order_id', None)
        if not order_ids and request_order_id:
            order_ids.add(request_order_id)
        if len(order_ids) == 1:
            try:
                product_id = tools.resolve_product(next(iter(order_ids)))
                if isinstance(product_id, str) and product_id:
                    result["product_id"] = product_id
            except Exception:
                result["error"] = E02
    # 未能唯一确定商品，交给检索节点返回 E02。

    return result
