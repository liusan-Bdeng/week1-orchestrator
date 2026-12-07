
"""C-1 图谱检索节点：根据商品 ID 和视觉标签检索售后规则。"""

import logging

from common.error_codes import E02

from ..state import DAMAGE_PRIORITY
from ..tools.evidence import valid_evidence

logger = logging.getLogger(__name__)


def empty_result():
    """生成独立的空路径结果，避免共享可变列表。"""
    return {
        "path_nodes": [],
        "path_rels": [],
        "hops": 0,
        "rule_ids": [],
        "category_id": None,
        "rule_evidence": None,
        "error": E02
    }


def validate_path(row):
    """检查 A-3 图谱检索返回的四字段及可选证据是否符合 v1.1 契约。"""

    required_keys = {
        "path_nodes",
        "path_rels",
        "hops",
        "rule_ids"
    }

    if not isinstance(row, dict):
        return False

    if not required_keys <= set(row) or set(row) - required_keys - {"rule_evidence", "category_id"}:
        return False

    # 三个列表均必须为字符串数组
    for key in ("path_nodes", "path_rels", "rule_ids"):
        if not isinstance(row[key], list):
            return False

        if not all(
            isinstance(item, str) and item.strip()
            for item in row[key]
        ):
            return False

    hops = row["hops"]

    if type(hops) is not int:
        return False

    # 无匹配规则的合法空结果
    if hops == 0:
        return (
            row["path_nodes"] == []
            and row["path_rels"] == []
            and row["rule_ids"] == []
        )

    # 正常检索只能是 3 跳或 4 跳
    if hops not in (3, 4):
        return False

    if len(row["path_nodes"]) != hops + 1:
        return False

    if len(row["path_rels"]) != hops:
        return False

    if not row["rule_ids"]:
        return False

    # 检查规则编号是否已按升序排列
    if row["rule_ids"] != sorted(row["rule_ids"]):
        return False

    return True


def graph_retrieve(state: dict, *, tools=None) -> dict:
    """符合 interface_v1.md 的公开节点调用入口。"""
    from ..tools.factory import public_node
    return public_node(state, graph_retrieve_with_tools, tools, kind="graph")


def graph_retrieve_with_tools(state: dict, tools=None) -> dict:
    """
    图谱检索节点内部实现，支持工具依赖注入。

    输入：
        product_id：商品 ID
        image_result：视觉识别结果

    输出：
        path_nodes：路径节点序列
        path_rels：路径关系序列
        hops：检索跳数
        rule_ids：命中的规则 ID
        category_id：品类 ID

    异常：
        商品 ID 缺失或无匹配规则时返回 E02。
        保留上游错误，不覆盖已有错误码。
    """

    # 1. 检查上游节点是否存在错误
    if state.get("error"):
        return {}

    # 2. 从意图路由节点获取商品 ID
    product_id = state.get("product_id")

    if not isinstance(product_id, str) or not product_id.strip():
        return empty_result()

    # 3. 从视觉结果中提取主要破损标签
    image_result = state.get("image_result") or {}

    damage_types = (
        image_result.get("damage_types", [])
        if isinstance(image_result, dict)
        else []
    )

    damage_type = None

    if isinstance(damage_types, list):
        damage_type = next(
            (
                label for label in DAMAGE_PRIORITY
                if label in damage_types
            ),
            None
        )

    # 4. 第二周图谱可依据订单快照选择窗口路径，订单节点仍负责输出 order_info。
    try:
        if tools is None:
            raise RuntimeError("缺少显式工具依赖；请使用公开节点入口")

        params = dict(product_id=product_id, damage_type=damage_type)
        if tools.window_aware:
            from .order_query import order_query_with_tools
            order = order_query_with_tools(state, tools).get('order_info')
            if order is not None:
                params['signed_days'] = order['signed_days']
        result = tools.retrieve_policy(**params)

        # 兼容原工程的 Retrieval 封装和普通字典
        row = result if isinstance(result, dict) else result.path

        # 5. 校验返回的四字段
        if not validate_path(row):
            logger.warning("图谱返回结构不符合 v1.1 契约")
            return empty_result()

        # 6. 处理无匹配规则情况
        if not row["rule_ids"]:
            return empty_result()

        # 7. 从路径中提取品类 ID
        categories = {
            node.split(":", 1)[1]
            for node in row["path_nodes"]
            if node.startswith("Category:")
            and node.split(":", 1)[1]
        }

        if len(categories) != 1:
            return empty_result()

        category_id = next(iter(categories))

        # 检查图谱返回的商品是否与检索商品一致
        if f"Product:{product_id}" not in row["path_nodes"]:
            return empty_result()

        if "category_id" in row and row["category_id"] != category_id:
            return empty_result()
        evidence = row.get("rule_evidence")
        # 缺失或不符合契约的标准不作推断；保留真实路径及 hops。
        if not valid_evidence(evidence) or (damage_type is not None and evidence["damage_type"] != damage_type):
            evidence = None
        if evidence is not None and any(n.startswith("Standard:") for n in row["path_nodes"]) and f"Standard:{evidence['standard_id']}" not in row["path_nodes"]:
            evidence = None
        # 8. 原样返回图谱四字段及标准证据，不把证据拼进路径。
        return {
            "path_nodes": row["path_nodes"],
            "path_rels": row["path_rels"],
            "hops": row["hops"],
            "rule_ids": row["rule_ids"],
            "category_id": category_id,
            "rule_evidence": evidence
        }

    except Exception as exc:
        logger.warning(
            "图谱检索异常：%s",
            type(exc).__name__
        )
        return empty_result()
