"""No-image, no-paid-API local acceptance; not D gold or live Neo4j certification."""
import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import get_args
from copy import deepcopy
from .state import Intent, initial_state, NODE_ORDER
from .nodes.intent_route import intent_route_delta
from .nodes.order_query import order_query_with_tools, ORDER_FIELDS, valid_order_info
from .nodes.graph_retrieve import graph_retrieve_with_tools
from .nodes.decide import decide_with_tools, select_rule_decision
from .tools.factory import W2_SEED, ROOT, unavailable_vision_tools, real_tools
from .graph import build_graph, offline_invoke
from .replay import read_runs, replay_once
from .preflight import inspect_inputs

DATE='2026-11-28'

def route_checks():
    assert get_args(Intent)==('售后退换','售后咨询','其他')
    cases=[('商品编号 P001，我想退货','售后退换'),('订单号 O20261128006，我要换货','售后退换'),('保修政策是什么','售后咨询'),('手机维修怎么处理','售后咨询'),('今天天气如何','其他')]
    cases += [(x,'其他') for x in ('@#$%^','123456','\x00',None,123,[],{},'', '  ')]
    rows=[]
    for query,want in cases:
        s={'query':query,'decision':'不可退换','rule_ids':['sentinel'],'error':None}
        before=deepcopy(s); d=intent_route_delta(s)
        assert s==before and set(d)<= {'intent','product_id','error'} and d['intent']==want
        error='E02' if isinstance(query,str) and not query.strip() else None
        assert d.get('error')==error
        rows.append({'query':query,'intent':d['intent'],'error':error})
    return rows

def order_checks(tools):
    cases=[('O20261125001','P001',None),('O_NOT_FOUND','P001','E03'),('O20261125001','P002','E03'),('O20261125001，订单号 O20261128006','P001','E03'),('O20261125001',None,'E02')]
    rows=[]
    for oid,pid,want in cases:
        d=order_query_with_tools({'query':'订单号 '+oid,'product_id':pid},tools)
        assert d.get('error')==want
        if want: assert d['order_info'] is None
        else: assert tuple(d['order_info'])==ORDER_FIELDS and valid_order_info(d['order_info']) and d['order_info']['signed_days']==6
        rows.append({'case':oid,'product_id':pid,**d})
    return rows

def decision_checks(tools):
    # Explicit manually supplied node input, NOT a vision return; real Neo4j drives graph; CSV drives orders.
    cases=[('P001','O20261125001','裂痕','可退换'),('P003','O20261125002','无明显破损','需人工'),('P005','O20261125003','污渍','不可退换')]
    rows=[]
    for pid,oid,label,want in cases:
        s=initial_state('node_'+pid,'订单号 '+oid+'，申请退换',None)
        s.update(intent='售后退换',product_id=pid,image_result={'damage_types':[label],'severity':2})
        s.update(graph_retrieve_with_tools(s,tools)); assert s['error'] is None and s['hops'] in (3,4)
        s.update(order_query_with_tools(s,tools)); assert valid_order_info(s['order_info'])
        path={k:s[k] for k in ('path_nodes','path_rels','hops','rule_ids')}
        detail=tools.retrieve_policy.lookup_rule_details(product_id=pid,path=path)
        rule=next(n['properties'] for n in detail['path_nodes'] if n['label']=='Rule')
        # Pure selector test assumes verified conditions as explicit test parameters.
        selected=select_rule_decision(rule,window_ok=True,threshold_ok=True,non_human=True)
        assert selected==want
        d=decide_with_tools(s,tools); assert d['decision']=='需人工'
        rows.append({'product_id':pid,'manual_input_label':label,'path':path,'order_info':s['order_info'],'rule_decision':rule['decision'],'selector_verified_conditions':selected,'actual_strict_decide':d})
    return rows

def trace_checks(tools,out,offline):
    trace=out/'trace.jsonl';trace.write_text('',encoding='utf-8')
    app=None if offline else build_graph(tools,trace)
    rows=[]; summary=[]
    with TemporaryDirectory() as temp:
        temp=Path(temp); invalid=temp/'unreadable.png';invalid.write_text('this is not an image',encoding='utf-8')
        for i,image in enumerate([temp/'missing.png',invalid,None],1):
            s=initial_state(f'local_error_{i}','订单号 O20261125001，申请退换',str(image) if image else None)
            run=offline_invoke(s,tools,trace,with_trace=True) if offline else app.invoke_with_trace(s)
            assert run.state['error']=='E01' and run.state['decision']=='需人工'
            assert [r['seq'] for r in run.trace]==list(range(1,6)) and [r['node'] for r in run.trace]==list(NODE_ORDER)
            rows.append({'task_id':s['task_id'],'decision':run.state['decision'],'error':run.state['error'],'seq':[r['seq'] for r in run.trace]})
            summary.append({'task_id':s['task_id'],'run_id':run.run_id,'engine':run.engine,'total_ms':run.total_ms,'node_sum_ms':sum(r['duration_ms'] for r in run.trace)})
    replays=[]
    for rid,rr in read_runs(trace).items():
        h1,_=replay_once(rr);h2,_=replay_once(rr);assert h1==h2
        replays.append({'run_id':rid,'replay_1_sha256':h1,'replay_2_sha256':h2,'status':'PASS'})
    (out/'run_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'replay_results.json').write_text(json.dumps(replays,ensure_ascii=False,indent=2),encoding='utf-8')
    return rows

def selector_checks():
    with (W2_SEED/'rules.csv').open(encoding='utf-8-sig',newline='') as f:
        rules=list(csv.DictReader(f))
    assert rules
    rows=[]
    for rule in rules:
        result=select_rule_decision(rule,window_ok=True,threshold_ok=True,non_human=True)
        assert result==rule['decision']
        rows.append({'rule_id':rule['rule_id'],'selector_result':result,'scope':'explicit unit input only'})
    return rows


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--step',choices=['all','intent','order','decide','trace','preflight'],default='all')
    p.add_argument('--out',default='logs/v14_local')
    p.add_argument('--graph',choices=['none','neo4j'],default='none')
    p.add_argument('--offline-diagnostic',action='store_true')
    a=p.parse_args(argv)
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    tools=unavailable_vision_tools(as_of=DATE,seed_dir=W2_SEED)
    driver=None
    try:
        if a.graph=='neo4j' and a.step in ('all','decide'):
            active,driver=real_tools(as_of=DATE,orders=W2_SEED/'orders.csv',products=W2_SEED/'products.csv',window_aware=True)
        else:
            active=None
        steps={'intent':route_checks,'order':lambda:order_checks(tools),
               'decide':lambda:decision_checks(active) if active else selector_checks(),
               'trace':lambda:trace_checks(tools,out,a.offline_diagnostic)}
        report={'scope':'local diagnostics, not Gold','graph_backend':a.graph,'steps':{}}
        for key,fn in steps.items():
            if a.step not in ('all',key):continue
            result=fn();report['steps'][key]={'status':'PASS','cases':result}
            print(f'[PASS] {key}: {len(result)} cases');print(json.dumps(result,ensure_ascii=False,indent=2))
            if key=='decide' and active is None: print('[NOT RUN] Neo4j strict node: use --graph neo4j')
        if a.step in ('all','preflight'):
            f=inspect_inputs(ROOT/'eval/tasks.json',W2_SEED/'orders.csv',ROOT/'vision/cache/labels.json',as_of=DATE)
            report['steps']['preflight']={'status':'READY' if f['ready'] else 'BLOCKED_INPUTS','report':f}
            print('[FORMAL]', 'READY' if f['ready'] else 'BLOCKED_INPUTS')
        (out/f'{a.step}_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return 0
    finally:
        if driver is not None: driver.close()
if __name__=='__main__':raise SystemExit(main())
