
"""C-1 裁决节点：依据图谱规则和订单事实生成售后结论。"""

import logging

from common.error_codes import E01, E02, E03, E04

from ..state import DAMAGE_PRIORITY
from ..tools.graph_tool import properties
from .graph_retrieve import validate_path


logger = logging.getLogger(__name__)

DECISIONS = (
    "可退换",
    "不可退换",
    "需人工"
)


def manual(reason, error=E02):
    """证据缺失或异常时，统一降级为人工处理。"""
    return {
        "decision": "需人工",
        "reason": reason,
        "error": error
    }


def decide(state: dict) -> dict:
    """符合 interface_v1.md 的公开裁决节点入口。"""
    return {**state, **decide_with_tools(state)}


def decide_with_tools(state: dict, tools=None) -> dict:
    """
    裁决节点内部实现，支持工具依赖注入。

    输入：
        image_result：视觉识别结果
        product_id：商品编号
        category_id：品类编号
        path_nodes：路径节点序列
        path_rels：路径关系序列
        hops：图谱跳数
        rule_ids：命中的规则编号
        order_info：订单事实

    输出：
        decision：可退换 / 不可退换 / 需人工
        reason：包含规则编号、时间窗口和匹配依据

    约束：
        不硬编码售后规则；
        不修改其他节点负责的字段；
        保留上游错误码；
        证据不足时转人工。
    """

    # 1. 检查上游错误
    error = state.get("error")

    if error:
        error_reasons = {
            E01: "图片无法读取，请重新上传图片",
            E02: "未取得完整的售后规则证据",
            E03: "未取得有效的订单事实",
            E04: "模型调用超时"
        }

        return manual(
            state.get("reason")
            or error_reasons.get(error, "前置节点执行失败"),
            error
        )

    if state.get("intent") not in (None, "售后退换"):
        return manual("当前仅支持订单关联的退换裁决，其他诉求需人工", E02)

    # 2. 检查图谱路径
    path = {
        "path_nodes": state.get("path_nodes", []),
        "path_rels": state.get("path_rels", []),
        "hops": state.get("hops", 0),
        "rule_ids": state.get("rule_ids", [])
    }

    if not validate_path(path):
        return manual("图谱路径结构不符合接口契约")

    a_mode = tools is not None and tools.mode in ("a-seed", "a-neo4j", "real")
    if path["hops"] not in (3,4) or (not a_mode and path["hops"] != 4):
        return manual("缺少完整的时间窗口或破损标准证据")
    if not any(n.startswith("Window:") for n in path["path_nodes"]) or (not a_mode and not any(n.startswith("Standard:") for n in path["path_nodes"])):
        return manual("缺少时间窗口证据")

    rule_ids = path["rule_ids"]

    if len(rule_ids) != 1:
        return manual("规则缺失或存在多条规则冲突")

    rule_id = rule_ids[0]

    # 3. 检查订单事实
    order = state.get("order_info")

    if not isinstance(order, dict) or not order:
        return manual("缺少订单事实", E03)

    product_id = state.get("product_id")
    category_id = state.get("category_id")

    if not product_id or not category_id:
        return manual("商品或品类信息缺失")

    if (
        order.get("product_id") != product_id
        or order.get("category_id") != category_id
    ):
        return manual("订单与图谱商品或品类不一致", E03)

    signed_days = order.get("signed_days")

    if type(signed_days) is not int or signed_days < 0:
        return manual("缺少有效的订单签收天数", E03)

    # 4. 从视觉结果取得破损标签
    image_result = state.get("image_result")

    if not isinstance(image_result, dict):
        return manual("缺少有效的视觉识别结果", E01)

    damage_types = image_result.get("damage_types")

    if (
        not isinstance(damage_types, list)
        or not damage_types
        or not all(d in DAMAGE_PRIORITY for d in damage_types)
    ):
        return manual("视觉破损标签缺失或不合法", E01)

    damage_type = next(
        label for label in DAMAGE_PRIORITY
        if label in damage_types
    )

    severity = image_result.get("severity")

    if type(severity) is not int or not 1 <= severity <= 3:
        return manual("视觉严重程度字段无效", E01)

    # 5. 核对路径中的商品、品类和规则
    expected_nodes = (
        f"Product:{product_id}",
        f"Category:{category_id}",
        f"Rule:{rule_id}"
    )

    if not all(
        node in path["path_nodes"]
        for node in expected_nodes
    ):
        return manual("路径商品、品类或规则不一致")

    # 6. 调用规则详情工具
    try:
        if tools is None:
            from ..tools.factory import mock_tools
            tools = mock_tools()

        reader = getattr(
            tools.retrieve_policy,
            "lookup_rule_details",
            None
        )

        if not callable(reader):
            return manual("当前图谱工具尚未提供规则详情接口")

        detail = reader(
            product_id=product_id,
            path=path
        )

    except Exception as exc:
        logger.warning(
            "规则详情读取异常：%s",
            type(exc).__name__
        )
        return manual("规则详情读取失败")

    if not isinstance(detail, dict):
        return manual("无法取得与检索路径对应的规则详情")

    if a_mode:
        from .a_decision import decide_a_evidence
        return decide_a_evidence(path, detail, signed_days, damage_type,
                                 demo_policy=tools.a_demo_policy)

    nodes = detail.get("path_nodes", [])

    if not isinstance(nodes, list):
        return manual("规则详情结构不合法")

    # 7. 提取规则、时间窗口、破损标准
    def get_properties(label):
        return [
            p for node in nodes
            if isinstance(
                p := properties(node, label),
                dict
            )
        ]

    rules = [
        p for p in get_properties("Rule")
        if p.get("rule_id") == rule_id
    ]

    windows = [
        p for p in get_properties("Window")
        if p.get("rule_id") == rule_id
    ]

    standards = [
        p for p in get_properties("Standard")
        if p.get("rule_id") == rule_id
        and p.get("damage_type") == damage_type
    ]

    if (
        len(rules) != 1
        or len(windows) != 1
        or len(standards) != 1
    ):
        return manual(
            f"规则 {rule_id} 的时间窗口或破损标准缺失"
        )

    rule = rules[0]
    window = windows[0]
    standard = standards[0]

    # 8. 检查时间窗口属性
    window_days = window.get("days")
    start_from = window.get("start_from")

    if (
        type(window_days) is not int
        or window_days < 0
        or start_from not in (
            "签收", "签收后", "signed", "signed_date"
        )
    ):
        return manual(
            f"规则 {rule_id} 的时间窗口属性无效"
        )

    window_ok = signed_days <= window_days

    # 9. 检查破损标准
    non_human = standard.get("is_non_human")
    threshold = standard.get("threshold")

    if type(non_human) is not bool:
        return manual(
            f"规则 {rule_id} 的破损标准无效"
        )

    if "threshold" not in standard:
        return manual(
            f"规则 {rule_id} 缺少破损阈值"
        )

    if threshold is not None and (
        type(threshold) is not int
        or not 1 <= threshold <= 3
    ):
        return manual(
            f"规则 {rule_id} 的破损阈值无效"
        )

    threshold_ok = (
        threshold is None
        or severity >= threshold
    )

    # 10. 从图谱规则读取裁决结论
    if window_ok and threshold_ok and non_human:
        decision = rule.get("decision")

    elif not window_ok:
        decision = rule.get("outside_window_decision")

    else:
        decision = rule.get("unmatched_decision")

    # 不存在明确规则结论时，禁止自行猜测
    if decision not in DECISIONS:
        return manual(
            f"规则 {rule_id} 未提供明确裁决结论，"
            f"签收 {signed_days} 天，"
            f"窗口 {window_days} 天"
        )

    # 11. 生成结构化证据对应的自然语言理由
    window_text = "满足" if window_ok else "不满足"
    threshold_text = "满足" if threshold_ok else "不满足"
    standard_text = "符合" if non_human else "不符合"

    reason = (
        f"依据规则 {rule_id}："
        f"订单已签收 {signed_days} 天，"
        f"规则窗口为 {window_days} 天，"
        f"{window_text}时间窗口要求；"
        f"主要破损类型为{damage_type}，"
        f"严重程度为 {severity}，"
        f"{threshold_text}破损阈值要求，"
        f"{standard_text}图谱中的非人为破损标准。"
        f"最终裁决：{decision}。"
    )

    # 12. 只写入本节点负责的裁决字段
    return {
        "decision": decision,
        "reason": reason
    }
