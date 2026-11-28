from dataclasses import replace
from pathlib import Path
import pytest
from orchestrator.state import initial_state, NODE_ORDER
from orchestrator.graph import FUNCTIONS, offline_invoke, build_graph
from orchestrator.tools.factory import mock_tools, FIXTURES
from orchestrator.nodes.image_understand import (
    image_understand as public_image,
    image_understand_with_tools
)

from common.error_codes import E01, E04
from orchestrator.nodes.intent_route import intent_route as public_intent, intent_route_delta as intent_route
from orchestrator.nodes.order_query import order_query as public_order, order_query_with_tools as order_query
from orchestrator.nodes.graph_retrieve import graph_retrieve as public_retrieve, graph_retrieve_with_tools as graph_retrieve
from orchestrator.nodes.decide import decide as public_decide, decide_with_tools as decide
image_understand = image_understand_with_tools


def state(order='MOCK-001', img='crack'):
    return initial_state(
        'test',
        f'订单号 {order}，商品编号 P_MOCK_01，商品破损申请退换',
        str(FIXTURES / 'images' / f'{img}.png')
    )

def through(n, s=None, tools=None):
    s=s or state(); tools=tools or mock_tools()
    for fn in FUNCTIONS[:n]:
        s={**s,**fn(s,tools)}
    return s



def test_image():
    """正常图片识别及输出字段检查。"""

    s = state()
    result = image_understand(s)

    assert result["image_result"]["damage_types"] == ["裂痕"]

    assert result["image_result"]["severity"] == 2

    assert result.get("error") is None

    assert set(result) == {"image_result"}

    # 原始 State 不应被节点直接修改
    assert s["image_result"] is None


def test_image_missing_path():
    """缺少图片路径时返回 E01。"""

    result = image_understand({})

    assert result["error"] == E01
    assert result["image_result"] is None
    assert "decision" not in result


def test_image_corrupt(tmp_path):
    """损坏图片无法解码时返回 E01。"""

    path = tmp_path / "bad.png"
    path.write_bytes(b"bad")

    result = image_understand({
        "image_path": str(path)
    })

    assert result["error"] == E01
    assert result["image_result"] is None


def test_image_timeout():
    """视觉模型超时时返回 E04。"""

    def timeout(_):
        raise TimeoutError()

    tools = replace(
        mock_tools(),
        recognize=timeout
    )

    result = image_understand_with_tools(
        state(),
        tools
    )

    assert result["error"] == E04
    assert result["image_result"] is None
    assert "decision" not in result


def test_image_invalid_result():
    """视觉模型返回非法字段时受控降级。"""

    tools = replace(
        mock_tools(),
        recognize=lambda _: {
            "damage_types": ["未知"]
        }
    )

    result = image_understand_with_tools(
        state(),
        tools
    )

    assert result["error"] == E04
    assert result["image_result"] is None


def test_image_b_error():
    """正确传播 B 角色返回的错误码。"""

    tools = replace(
        mock_tools(),
        recognize=lambda _: {
            "error": E04
        }
    )

    result = image_understand_with_tools(
        state(),
        tools
    )

    assert result["error"] == E04


def test_image_preserve_error():
    """不覆盖已有错误码。"""

    result = image_understand({
        "error": E01
    })

    assert result == {}




def test_intent():
    """测试正常售后退换意图及商品 ID 提取。"""
    result = intent_route({
        "query": "订单号 MOCK-001，商品编号 P_MOCK_01，申请退换"
    })

    assert result["intent"] == "售后退换"
    assert result["product_id"] == "P_MOCK_01"
    assert result.get("error") is None
    assert "decision" not in result
    assert "rule_ids" not in result


def test_intent_consult():
    """测试售后咨询意图。"""
    result = intent_route({
        "query": "请问商品的售后政策是什么？"
    })

    assert result["intent"] == "售后咨询"
    assert result.get("error") is None


def test_intent_other():
    """测试无法归类的用户诉求。"""
    result = intent_route({
        "query": "你好"
    })

    assert result["intent"] == "其他"
    assert result.get("error") is None


def test_intent_empty_query():
    """测试用户诉求为空。"""
    result = intent_route({
        "query": ""
    })

    assert result["error"] == "E02"
    assert "decision" not in result


def test_intent_missing_product():
    """测试未提供商品 ID 时不编造商品编号。"""
    result = intent_route({
        "query": "订单号 MOCK-001，申请退换"
    })

    assert result["intent"] == "售后退换"
    assert result.get("product_id") is None


def test_intent_multiple_products():
    """测试多个商品 ID 时不随意选取。"""
    result = intent_route({
        "query": "商品编号 P001，商品编号 P002，申请退换"
    })

    assert result.get("product_id") is None


def test_intent_preserve_error():
    """测试不覆盖上游错误。"""
    result = intent_route({
        "query": "商品编号 P001，申请退换",
        "error": "E01"
    })

    assert result == {"intent": "其他"}



def test_order():
    """正常查询订单，获取完整订单事实。"""

    result = order_query({
        "query": "订单号 MOCK-001，商品编号 P_MOCK_01，申请退换",
        "product_id": "P_MOCK_01",
        "category_id": "C_MOCK_01"
    })

    assert result["order_info"]["order_id"] == "MOCK-001"
    assert result["order_info"]["product_id"] == "P_MOCK_01"
    assert result["order_info"]["signed_days"] == 6

    assert result.get("error") is None
    assert "decision" not in result
    assert "product_id" not in result
    assert "category_id" not in result

def test_order_outside_window():
    """查询签收第9天的订单。"""

    result = order_query({
        "query": "订单号 MOCK-002，申请退换",
        "product_id": "P_MOCK_01",
        "category_id": "C_MOCK_01"
    })

    assert result["order_info"]["signed_days"] == 9
    assert result.get("error") is None

def test_order_boundary():
    """查询签收第7天的边界订单。"""

    result = order_query({
        "query": "订单号 MOCK-003，申请退换",
        "product_id": "P_MOCK_01",
        "category_id": "C_MOCK_01"
    })

    assert result["order_info"]["signed_days"] == 7
    assert result.get("error") is None

def test_order_not_found():
    """订单不存在时返回 E03。"""

    result = order_query({
        "query": "订单号 NO-ORDER，申请退换",
        "product_id": "P_MOCK_01"
    })

    assert result["error"] == "E03"
    assert result["order_info"] is None

def test_order_missing_id():
    """未提供订单号时返回 E03。"""

    result = order_query({
        "query": "商品破损，申请退换",
        "product_id": "P_MOCK_01"
    })

    assert result["error"] == "E03"
    assert result["order_info"] is None

def test_order_multiple_ids():
    """多个订单号时不随意选择。"""

    result = order_query({
        "query": "订单号 MOCK-001，订单号 MOCK-002，申请退换",
        "product_id": "P_MOCK_01"
    })

    assert result["error"] == "E03"
    assert result["order_info"] is None

def test_order_product_mismatch():
    """订单商品与图谱商品不一致。"""

    result = order_query({
        "query": "订单号 MOCK-001，申请退换",
        "product_id": "P_MOCK_02"
    })

    assert result["error"] == "E03"
    assert result["order_info"] is None

def test_order_category_mismatch():
    """订单品类与图谱品类不一致。"""

    result = order_query({
        "query": "订单号 MOCK-001，申请退换",
        "product_id": "P_MOCK_01",
        "category_id": "C_WRONG"
    })

    assert result["error"] == "E03"
    assert result["order_info"] is None

def test_order_preserve_error():
    """保留上游节点的错误码。"""

    result = order_query({
        "query": "订单号 MOCK-001，申请退换",
        "product_id": "P_MOCK_01",
        "error": "E02"
    })

    assert result == {}



def test_retrieve():
    """正常图谱检索，不依赖订单查询结果。"""

    result = graph_retrieve({
        "product_id": "P_MOCK_01",
        "image_result": {
            "damage_types": ["裂痕"]
        }
    })

    assert result["hops"] == 4
    assert result["rule_ids"] == ["R_MOCK_CRACK"]
    assert result["category_id"] == "C_MOCK_01"

    assert len(result["path_nodes"]) == 5
    assert len(result["path_rels"]) == 4

    assert all(
        isinstance(item, str)
        for item in result["path_nodes"]
    )

    assert all(
        isinstance(item, str)
        for item in result["path_rels"]
    )

    assert result.get("error") is None
    assert "decision" not in result
    assert "policy_path" not in result


def test_retrieve_missing_product():
    """商品 ID 缺失时返回 E02。"""

    result = graph_retrieve({
        "image_result": {
            "damage_types": ["裂痕"]
        }
    })

    assert result["error"] == "E02"
    assert result["hops"] == 0
    assert result["path_nodes"] == []
    assert result["path_rels"] == []
    assert result["rule_ids"] == []


def test_retrieve_unknown_product():
    """商品不存在时返回空路径。"""

    result = graph_retrieve({
        "product_id": "UNKNOWN_PRODUCT",
        "image_result": {
            "damage_types": ["裂痕"]
        }
    })

    assert result["error"] == "E02"
    assert result["hops"] == 0
    assert result["rule_ids"] == []


def test_retrieve_damage_filter():
    """验证视觉标签确实影响检索结果。"""

    crack = graph_retrieve({
        "product_id": "P_MOCK_01",
        "image_result": {
            "damage_types": ["裂痕"]
        }
    })

    stain = graph_retrieve({
        "product_id": "P_MOCK_01",
        "image_result": {
            "damage_types": ["污渍"]
        }
    })

    assert crack["rule_ids"] == ["R_MOCK_CRACK"]
    assert stain["rule_ids"] == ["R_MOCK_STAIN"]

    assert crack["rule_ids"] != stain["rule_ids"]


def test_retrieve_damage_priority():
    """多个标签同时存在时选择优先级最高的标签。"""

    result = graph_retrieve({
        "product_id": "P_MOCK_01",
        "image_result": {
            "damage_types": ["污渍", "裂痕"]
        }
    })

    assert result["rule_ids"] == ["R_MOCK_CRACK"]


def test_retrieve_preserve_error():
    """上游视觉识别失败时，不覆盖原始错误码。"""

    result = graph_retrieve({
        "product_id": "P_MOCK_01",
        "error": "E01"
    })

    assert result == {}




def test_decide():
    """窗口内，完整证据支持可退换。"""

    result = decide(through(4))

    assert result["decision"] == "可退换"
    assert "R_MOCK_CRACK" in result["reason"]
    assert "7 天" in result["reason"]
    assert result.get("error") is None


def test_decide_outside_window():
    """签收第9天，超出裂痕规则窗口。"""

    result = decide(
        through(4, state("MOCK-002"))
    )

    assert result["decision"] == "不可退换"
    assert "9 天" in result["reason"]
    assert result.get("error") is None


def test_decide_boundary():
    """签收第7天，符合窗口边界。"""

    result = decide(
        through(4, state("MOCK-003"))
    )

    assert result["decision"] == "可退换"


def test_decide_missing_order():
    """缺少订单事实时转人工。"""

    s = through(4)
    s["order_info"] = None

    result = decide(s)

    assert result["decision"] == "需人工"
    assert result["error"] == "E03"


def test_decide_missing_rule():
    """缺少图谱规则时转人工。"""

    s = through(4)
    s["rule_ids"] = []

    result = decide(s)

    assert result["decision"] == "需人工"
    assert result["error"] == "E02"


def test_decide_preserve_error():
    """上游任何错误都不得产生自动退换裁决。"""

    for code in ("E01", "E02", "E03", "E04"):

        result = decide({
            "error": code
        })

        assert result["decision"] == "需人工"
        assert result["error"] == code


def test_decide_stain():
    """不同破损标签使用不同图谱规则窗口。"""

    result = decide(
        through(4, state(img="stain"))
    )

    assert result["decision"] == "不可退换"
    assert "R_MOCK_STAIN" in result["reason"]
    assert "3 天" in result["reason"]


def test_decide_order_mismatch():
    """订单商品与检索商品不一致时转人工。"""

    s = through(4)

    s["order_info"] = {
        **s["order_info"],
        "product_id": "WRONG_PRODUCT"
    }

    result = decide(s)

    assert result["decision"] == "需人工"
    assert result["error"] == "E03"


def test_decide_output_fields():
    """裁决节点不再输出旧版扩展字段。"""

    result = decide(through(4))

    assert set(result) == {"decision", "reason"}


@pytest.mark.parametrize('fn',FUNCTIONS)
def test_missing_parameters(fn):
    r=fn({}); assert r.get('error')

@pytest.mark.parametrize('order,img,decision,error',[('MOCK-001','crack','可退换',None),('MOCK-002','crack','不可退换',None),('MOCK-003','crack','可退换',None),('NO-ORDER','crack','需人工','E03'),('MOCK-001','missing','需人工','E02'),('MOCK-001','not_exists','需人工','E01'),('MOCK-001','stain','不可退换',None)])
def test_offline_end_to_end(order,img,decision,error):
    run=offline_invoke(state(order,img), with_trace=True); r=run.state
    assert r['decision']==decision and r['error']==error
    assert [x['node'] for x in run.trace]==list(NODE_ORDER)
    assert [x['seq'] for x in run.trace]==list(range(1,6))


def test_timeout():
    def timeout(_): raise TimeoutError()
    r=offline_invoke(state(),replace(mock_tools(),recognize=timeout)); assert r['error']=='E04' and r['decision']=='需人工'


def test_missing_standard():
    """仅取得3跳路径、缺少破损标准时转人工。"""

    s = through(4)

    s["path_nodes"] = s["path_nodes"][:-1]
    s["path_rels"] = s["path_rels"][:-1]
    s["hops"] = 3

    result = decide(s)

    assert result["decision"] == "需人工"
    assert result["error"] == "E02"


def test_label_changes_retrieval():
    a=through(4,state(img='crack')); b=through(4,state(img='stain')); assert a['rule_ids']!=b['rule_ids']


def test_state_isolation():
    a=offline_invoke(state(),with_trace=True); b=offline_invoke(state(),with_trace=True)
    assert a.run_id!=b.run_id and len(a.trace)==len(b.trace)==5
    assert a.state == b.state


def test_real_langgraph(tmp_path):
    pytest.importorskip('langgraph',reason='需要安装 LangGraph 0.6.x')
    app=build_graph(log_path=tmp_path/'trace.jsonl'); run=app.invoke_with_trace(state()); a=run.state; b=app.invoke(state('MOCK-002'))
    assert a['decision']=='可退换' and b['decision']=='不可退换'
    assert [r['seq'] for r in run.trace]==list(range(1,6))
    from orchestrator.state import STATE_FIELDS
    assert set(a)==STATE_FIELDS and set(b)==STATE_FIELDS
    assert len((tmp_path/'trace.jsonl').read_text(encoding='utf-8').splitlines()) == 10
    diagram=app.get_graph().draw_mermaid(); assert all(n in diagram for n in NODE_ORDER)



def test_frozen_state_contract():
    from orchestrator.state import AgentState, STATE_FIELDS
    assert len(STATE_FIELDS)==15
    assert AgentState.__required_keys__ == {'task_id','query','intent'}
    s=initial_state('x','  原始文本  ')
    assert s['query']=='  原始文本  ' and s['image_path'] is None
    assert 'intent' not in s and s['hops']==0
    assert initial_state('y','x')['path_nodes'] is not s['path_nodes']


def test_public_nodes_full_state():
    from orchestrator.state import STATE_FIELDS
    s=state()
    for fn in (public_image,public_intent,public_retrieve,public_order,public_decide):
        old=s.copy(); s=fn(s)
        assert old.keys() <= s.keys()
        assert s['query']==old['query'] and s['task_id']==old['task_id']
    assert set(s)==STATE_FIELDS and s['decision']=='可退换'


def test_trace_independent_and_actual_params(tmp_path):
    import json
    from orchestrator.state import STATE_FIELDS
    path=tmp_path/'trace.jsonl'
    run=offline_invoke(state(),log_path=path,with_trace=True)
    assert set(run.state)==STATE_FIELDS
    rows=[json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
    assert len(rows)==5 and all(type(r['duration_ms']) is int for r in rows)
    assert rows[2]['tool_calls'][0]['params']=={'product_id':'P_MOCK_01','damage_type':'裂痕'}
    assert rows[4]['tool_calls'][0]['result']['rule_ids']==['R_MOCK_CRACK']


def test_failure_does_not_call_tools():
    def forbidden(*a,**kw):
        raise AssertionError('工具不应执行')
    tools=replace(mock_tools(),retrieve_policy=forbidden,lookup_order=forbidden)
    run=offline_invoke(state(img='not_exists'),tools,with_trace=True)
    assert run.state['error']==E01 and run.state['decision']=='需人工'
    assert run.state['intent']=='其他'
    assert run.trace[2]['skipped'] and run.trace[3]['skipped']
    assert run.trace[2]['tool_calls']==[]


