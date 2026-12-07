
"""C-1 裁决节点：依据图谱规则和订单事实生成售后结论。"""

import logging

from common.error_codes import E01, E02, E03, E04

from ..state import DAMAGE_PRIORITY
from ..tools.graph_tool import properties
from ..tools.evidence import valid_evidence, project_evidence
import re
from .graph_retrieve import validate_path
from .order_query import valid_order_info


logger = logging.getLogger(__name__)

DECISIONS = (
    "可退换",
    "不可退换",
    "需人工"
)


def select_rule_decision(rule, *, window_ok, threshold_ok, non_human):
    """Select a data-defined outcome only after the caller has verified conditions."""
    key = ('outside_window_decision' if not window_ok else
           'decision' if threshold_ok and non_human else 'unmatched_decision')
    result = rule.get(key)
    return result if result in DECISIONS else None


def manual(reason, error=E02):
    """证据缺失或异常时，统一降级为人工处理。"""
    return {
        "decision": "需人工",
        "reason": reason,
        "error": error
    }


def decide(state: dict, *, tools=None) -> dict:
    """符合 v1.1 的公开裁决节点入口。"""
    from ..tools.factory import public_node
    return public_node(state, decide_with_tools, tools, kind="decide")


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
            E04: "视觉服务不可用或模型调用失败，已转人工"
        }

        return manual(
            state.get("reason")
            or error_reasons.get(error, "前置节点执行失败"),
            error
        )

    if state.get("intent") not in ((None, "售后退换", "售后咨询") if tools is not None and tools.window_aware else (None, "售后退换")):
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

    a_mode = tools is not None and tools.mode in ("a-seed", "a-neo4j", "demo-neo4j", "real", "real-cache")
    if path["hops"] not in (3,4):
        return manual("缺少完整的时间窗口或破损标准证据")

    rule_ids = path["rule_ids"]

    if len(rule_ids) != 1:
        return manual("规则缺失或存在多条规则冲突")

    rule_id = rule_ids[0]

    # 3. 检查订单事实
    order = state.get("order_info")

    if not valid_order_info(order):
        return manual("缺少订单事实", E03)

    product_id = state.get("product_id")
    category_id = state.get("category_id")

    if not product_id or not category_id:
        return manual("商品或品类信息缺失")

    if (
        order.get("product_id") != product_id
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

    evidence = state.get("rule_evidence")
    if not valid_evidence(evidence) or evidence["damage_type"] != damage_type:
        evidence = None
    standard_nodes = [n for n in path["path_nodes"] if n.startswith("Standard:")]
    if evidence is not None and standard_nodes and f"Standard:{evidence['standard_id']}" not in standard_nodes:
        evidence = None

    # 6. 调用规则详情工具，只为取得真实规则结论与窗口；不得补写 State 证据。
    try:
        if tools is None:
            raise RuntimeError("缺少显式工具依赖；请使用公开节点入口")

        reader = getattr(
            tools.retrieve_policy,
            "lookup_rule_details",
            None
        )

        if not callable(reader):
            return manual(f"规则 {rule_id} 的窗口天数未知：图谱工具未提供详情接口")

        detail = reader(
            product_id=product_id,
            path=path
        )

    except Exception as exc:
        logger.warning(
            "规则详情读取异常：%s",
            type(exc).__name__
        )
        return manual(f"规则 {rule_id} 的窗口天数未知：规则详情读取失败")

    if not isinstance(detail, dict):
        return manual(f"规则 {rule_id} 的窗口天数未知：无法取得与检索路径对应的详情")

    if a_mode:
        from .a_decision import decide_a_evidence
        return decide_a_evidence(path, detail, signed_days, damage_type, evidence,
                                 demo_policy=tools.a_demo_policy and tools.mode in ("a-seed", "a-neo4j"),
                                 week2=tools.window_aware,window_first=tools.a_window_first)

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
        
    ):
        return manual(
            f"规则 {rule_id} 的时间窗口或破损标准缺失"
        )

    rule = rules[0]
    window = windows[0]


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

    # 9. v1.1 必须使用检索节点的证据；缺省 null 永远转人工。
    prefix = f"规则 {rule_id}，签收 {signed_days} 天，窗口 {window_days} 天；"
    if evidence is None:
        return {"decision": "需人工", "reason": prefix + "缺少 rule_evidence，需人工复核。"}
    if len(standards) != 1 or project_evidence(detail, damage_type) != evidence:
        return manual(prefix + "规则标准与检索证据不一致")
    non_human = evidence["is_non_human"]
    threshold = evidence["threshold"]
    # Only explicit machine-readable severity threshold in the diagnostic fixture.
    match = re.fullmatch(r"严重度≥([1-3])", threshold)
    if not match:
        return {"decision": "需人工", "reason": prefix + "文字阈值无法验证，需人工复核。"}
    threshold_ok = severity >= int(match.group(1))

    # 10. 从图谱规则读取裁决结论
    decision = select_rule_decision(rule, window_ok=window_ok,
                                    threshold_ok=threshold_ok, non_human=non_human)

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
