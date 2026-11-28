"""A's supplied files + offline/fake-driver verification; optional live integration."""
import os
import sys
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import pytest
from orchestrator.graph import offline_invoke, build_graph
from orchestrator.state import initial_state, STATE_FIELDS, NODE_ORDER
from orchestrator.tools.factory import a_seed_tools, A_SEED, FIXTURES, ROOT, real_tools
from orchestrator.tools.a_seed import ASeedGraphTool, ASeedOrderTool
from orchestrator.tools.graph_tool import Neo4jGraphTool, select_a_path
from orchestrator.errors import ToolFailure

DATE='2026-11-28'
QUERIES=ROOT/'graph/queries'


def state(order='O20261125001', img='crack', product=None):
    q=f'订单号 {order}，'+(f'商品编号 {product}，' if product else '')+'申请退换'
    return initial_state('a-test',q,str(FIXTURES/'images'/f'{img}.png'))


@pytest.mark.parametrize('order,product,category,days',[
    ('O20261125001','P001','C_MOBILE',6),('O20261125002','P005','C_APPLIANCE',13),('O20261125003','P007','C_CLOTHING',3)])
def test_a_orders(order,product,category,days):
    tool=ASeedOrderTool(A_SEED/'orders.csv',A_SEED/'products.csv',DATE)
    assert tool.resolve_product(order)==product
    r=tool(order)
    assert {'order_id','product_id','signed_date','buyer_id','status','category_id','signed_days','as_of_date'}==set(r)
    assert r['signed_days']==days and r['category_id']==category and r['status']=='已签收'


@pytest.mark.parametrize('order,img,expected,hops,rid',[
    ('O20261125001','crack','可退换',4,'R1'),
    ('O20261125002','crack','需人工',4,'R2'),
    ('O20261125003','stain','不可退换',4,'R3'),
    ('O20261125001','stain','需人工',3,'R1')])
def test_a_seed_workflow(order,img,expected,hops,rid):
    tools=a_seed_tools(as_of=DATE,a_demo_policy=True)
    run=offline_invoke(state(order,img),tools,with_trace=True)
    assert run.state['decision']==expected and run.state['error'] is None
    assert run.state['hops']==hops and run.state['rule_ids']==[rid]
    assert set(run.state)==STATE_FIELDS and [r['node'] for r in run.trace]==list(NODE_ORDER)
    assert run.trace[1]['tool_calls'][0]['tool']=='resolve_product'
    assert 'signed_days' not in run.trace[1]['tool_calls'][0]
    assert run.trace[2]['tool_calls'][0]['params']['damage_type']=={'crack':'裂痕','stain':'污渍'}[img]
    assert run.trace[4]['tool_calls'][0]['result']['evidence_source']=='a-seed-csv'
    assert all(r['tool_mode']=='a-seed' and r['a_demo_policy'] for r in run.trace)
    assert rid in run.state['reason'] and '窗口' in run.state['reason']
    assert run.state==offline_invoke(state(order,img),tools)


@pytest.mark.parametrize('order,img',[('O20261125001','crack'),('O20261125003','stain')])
def test_a_conservative_default(order,img):
    r=offline_invoke(state(order,img),a_seed_tools(as_of=DATE))
    assert r['decision']=='需人工' and r['error'] is None and '文字阈值' in r['reason']


def test_a_outside_window_no_invented_policy():
    r=offline_invoke(state(),a_seed_tools(as_of='2026-12-01',a_demo_policy=True))
    assert r['decision']=='需人工' and '未定义超窗' in r['reason']


def test_a_boundary():
    assert offline_invoke(state(),a_seed_tools(as_of='2026-11-29',a_demo_policy=True))['decision']=='可退换'


@pytest.mark.parametrize('product',['P003','P004','P009','P010','P999'])
def test_a_no_rules(product):
    r=offline_invoke(state(product=product),a_seed_tools(as_of=DATE))
    assert r['error']=='E02' and r['decision']=='需人工' and r['hops']==0


def test_a_product_mismatch():
    r=offline_invoke(state(product='P005'),a_seed_tools(as_of=DATE,a_demo_policy=True))
    assert r['error']=='E03' and r['decision']=='需人工'


def test_a_unknown_order():
    tools=a_seed_tools(as_of=DATE)
    assert offline_invoke(state('UNKNOWN'),tools)['error']=='E02'
    assert offline_invoke(state('UNKNOWN',product='P001'),tools)['error']=='E03'


def test_a_invalid_date():
    with pytest.raises(ValueError): a_seed_tools(as_of='bad')
    assert offline_invoke(state(),a_seed_tools(as_of='2026-11-20'))['error']=='E03'


@pytest.fixture
def fake_a_driver(monkeypatch):
    """Run C's adapter against a fake driver using A CSV values, not a DB."""
    monkeypatch.setitem(sys.modules,'neo4j',SimpleNamespace(Query=lambda text,timeout:text))
    seed=ASeedGraphTool(A_SEED); calls=[]
    templates={(QUERIES/f'q_rule_{i}.cypher').read_text(encoding='utf-8'):i for i in (1,2,3)}
    class Session:
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def execute_read(self,fn): return fn(self)
        def run(self,query,parameters):
            calls.append((query,parameters))
            if query in templates:
                rows=seed._rows(parameters['product_id'],parameters.get('damage_type'),templates[query])
            else:
                assert 'properties(r) AS rule' in query and 'HasWindow' in query
                p=parameters
                paths=seed._rows(p['product_id'],None,3 if 'standard_id' in p else 1)
                row=next((r for r in paths if r['path_nodes'][1:4]==[f"Category:{p['category_id']}",f"Rule:{p['rule_id']}",f"Window:{p['window_id']}"] and ('standard_id' not in p or r['path_nodes'][-1]==f"Standard:{p['standard_id']}")),None)
                detail=seed.lookup_rule_details(product_id=p['product_id'],path=row) if row else None
                rows=[{**{n['label'].lower():n['properties'] for n in detail['path_nodes']},'standard':next((n['properties'] for n in detail['path_nodes'] if n['label']=='Standard'),None)}] if detail else []
            return [SimpleNamespace(data=lambda row=row:row) for row in rows]
    return SimpleNamespace(session=lambda **_:Session()),calls,seed


@pytest.mark.parametrize('order,img,hops,rid', [('O20261125001','crack',4,'R1'),('O20261125001','stain',3,'R1'),('O20261125003','stain',4,'R3')])
def test_actual_a_templates_fake_driver(fake_a_driver,order,img,hops,rid):
    driver,calls,seed=fake_a_driver
    base=a_seed_tools(as_of=DATE,a_demo_policy=True)
    graph=Neo4jGraphTool(driver,QUERIES,'neo4j')
    tools=replace(base,retrieve_policy=graph,mode='a-neo4j')
    result=offline_invoke(state(order,img),tools,with_trace=True)
    assert result.state==offline_invoke(state(order,img),base)
    assert result.state['hops']==hops and result.state['rule_ids']==[rid]
    assert len(calls)==4
    product=result.state['product_id']; label=result.state['image_result']['damage_types'][0]
    assert calls[0][1]=={'product_id':product}
    assert calls[1][1]==calls[2][1]=={'product_id':product,'damage_type':label}
    assert calls[3][1]['rule_id']==rid
    assert ('standard_id' in calls[3][1])==(hops==4)
    assert result.trace[4]['tool_calls'][0]['result']['evidence_source']=='neo4j-a-schema'


def test_a_reject_bad_path_or_inconsistent_queries():
    seed=ASeedGraphTool(A_SEED)
    batches={i:seed._rows('P001','裂痕',i) for i in (1,2,3)}
    batches[2]=[]
    with pytest.raises(ToolFailure): select_a_path(batches,'P001')


def test_a_reject_invalid_details_without_db():
    with pytest.raises(ToolFailure): Neo4jGraphTool(None,QUERIES).lookup_rule_details(product_id='P001',path={})


def test_a_langgraph_seed():
    pytest.importorskip('langgraph')
    run=build_graph(a_seed_tools(as_of=DATE,a_demo_policy=True)).invoke_with_trace(state())
    assert run.state['decision']=='可退换' and run.state['rule_ids']==['R1'] and len(run.trace)==5


@pytest.mark.skipif(os.getenv('RUN_LIVE_NEO4J')!='1',reason='需要已灌入 A 种子数据的真实 Neo4j；显式 RUN_LIVE_NEO4J=1')
def test_a_live_neo4j():
    tools,driver=real_tools(as_of=DATE,mode='a-neo4j',a_demo_policy=True)
    try:
        app=build_graph(tools)
        for order,img in [('O20261125001','crack'),('O20261125003','stain'),('O20261125002','crack'),('O20261125001','stain')]:
            result=app.invoke_with_trace(state(order,img))
            assert result.state==offline_invoke(state(order,img),a_seed_tools(as_of=DATE,a_demo_policy=True))
            assert len(result.trace[2]['tool_calls'][0]['meta']['executed'])==3
    finally: driver.close()
