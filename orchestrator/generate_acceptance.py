"""Generate measured C-3 examples; A examples are diagnostics, not D gold cases."""
import argparse
import json
from pathlib import Path
from .graph import build_graph, offline_invoke
from .state import initial_state
from .tools.factory import FIXTURES, mock_tools, a_seed_tools, real_tools


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=['mock','a-seed','a-neo4j'],default='mock')
    p.add_argument('--as-of',help='A 模式参考日期（必填）')
    p.add_argument('--a-demo-policy',action='store_true')
    p.add_argument('--offline-diagnostic',action='store_true')
    p.add_argument('--out',help='输出目录，会覆盖同名样例文件')
    args=p.parse_args(argv)
    if args.offline_diagnostic and args.mode=='a-neo4j': p.error('真实 Neo4j 模式需真实 LangGraph')
    if args.mode!='mock' and not args.as_of: p.error('A 模式必须指定 --as-of')
    if args.mode=='mock' and args.a_demo_policy: p.error('Mock 模式不使用 A 演示策略')
    out=Path(args.out or f'logs/{args.mode}_acceptance'); out.mkdir(parents=True,exist_ok=True)
    trace=out/'trace_sample.jsonl'; driver=None
    try:
        if args.mode=='mock':
            tools=mock_tools()
            cases=[('MOCK-001','P_MOCK_01','crack','可退换'),('MOCK-002','P_MOCK_01','crack','不可退换'),('MOCK-003','P_MOCK_01','crack','可退换')]
        else:
            tools=a_seed_tools(as_of=args.as_of,a_demo_policy=args.a_demo_policy) if args.mode=='a-seed' else None
            if tools is None: tools,driver=real_tools(as_of=args.as_of,mode='a-neo4j',a_demo_policy=args.a_demo_policy)
            # At the example reference date the windows are all in range. Other dates
            # produce real outputs without pretending to know D's gold labels.
            cases=[('O20261125001',None,'crack',None),('O20261125002',None,'crack',None),('O20261125003',None,'stain',None)]
        app=None if args.offline_diagnostic else build_graph(tools,trace)
        trace.write_text('',encoding='utf-8')
        if app:
            (out/'workflow.mmd').write_text(app.get_graph().draw_mermaid(),encoding='utf-8')
        summaries=[]; lines=[]
        for idx,(order,product,img,expected) in enumerate(cases,1):
            q=f'订单号 {order}，'+(f'商品编号 {product}，' if product else '')+'申请退换'
            data=initial_state(f'{args.mode}_{idx:03d}',q,str(FIXTURES/'images'/f'{img}.png'))
            run=offline_invoke(data,tools,trace,with_trace=True) if args.offline_diagnostic else app.invoke_with_trace(data)
            if expected is not None: assert run.state['decision']==expected
            summaries.append(dict(run_id=run.run_id,task_id=data['task_id'],engine=run.engine,tool_mode=tools.mode,
                                  a_demo_policy=tools.a_demo_policy,as_of=args.as_of,total_ms=run.total_ms,
                                  node_sum_ms=sum(r['duration_ms'] for r in run.trace)))
            lines.append(f'{data["task_id"]}: {run.engine}, {tools.mode}, a_demo_policy={tools.a_demo_policy}, as_of={args.as_of}')
            for row in run.trace: lines.append(f"[{row['seq']}] {row['node']} {row['status']} {row['duration_ms']} ms")
            lines.append(json.dumps({k:run.state[k] for k in ('product_id','category_id','decision','rule_ids','hops','reason','error')},ensure_ascii=False))
        (out/'run_summary.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf-8')
        (out/'demo_outputs.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        print('\n'.join(lines))
    finally:
        if driver is not None: driver.close()

if __name__=='__main__': main()
