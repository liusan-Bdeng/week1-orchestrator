"""C acceptance checker; official D tasks require real runtime (no automatic mock).
Legacy simulated smoke scoring is retired; use the independent tests for outage demonstrations.
"""
import argparse, json, sys
from pathlib import Path
from .state import initial_state
from .tools.factory import ROOT, W2_SEED
from .service import open_runtime
from .replay import read_runs, replay_once
from eval.validate import validate
from eval.task_paths import image_file, path_matches


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tasks',default='eval/tasks.json');p.add_argument('--as-of',required=True)
    p.add_argument('--out',default='logs/live_eval');p.add_argument('--cache',help='B2-3 labels.json，正式跑批必须使用真实模型缓存');p.add_argument('--orders');p.add_argument('--smoke',action='store_true');p.add_argument('--offline-diagnostic',action='store_true');p.add_argument('--a-demo-policy',action='store_true')
    a=p.parse_args(argv)
    if a.smoke or a.offline_diagnostic or a.a_demo_policy: p.error('旧模拟跑批已停用；异常演示请使用 demo_e2e --mode vision-unavailable，正式评测须提供真实缓存')
    if not a.cache or not Path(a.cache).is_file(): p.error('正式跑批须提供 B2-3 真实标签缓存 --cache vision/cache/labels.json；不允许实时批量调模型')
    file=Path(a.tasks)
    if not file.is_file(): p.error(f'缺评测文件 {file}；请由 D 提供正式任务集')
    tasks=json.loads(file.read_text(encoding='utf-8'))
    errors,stats=validate(tasks,str(file.parent.resolve()),True)
    if len(tasks)!=20: errors.append('正式 M2 要求 20 条任务')
    # validate.py treats null fields leniently; C cannot invoke incomplete cases.
    if not all(isinstance(t,dict) and isinstance(t.get('task_id'),str) and isinstance(t.get('query'),str) and isinstance(t.get('image_path'),str) and t.get('gold_answer') in ('可退换','不可退换','需人工') for t in tasks): errors.append('task_id/query/image_path/gold_answer 必须非空字符串')
    if errors:
        print('\n'.join('[FAIL] '+e for e in errors));return 1
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True);trace=out/'trace_sample.jsonl';trace.write_text('',encoding='utf-8')
    from .preflight import inspect_inputs
    report=inspect_inputs(file,Path(a.orders or W2_SEED/'orders.csv'),Path(a.cache),as_of=a.as_of)
    if not report['ready']:
        print(json.dumps(report,ensure_ascii=False,indent=2)); return 2
    ctx=open_runtime(as_of=a.as_of,orders=a.orders or W2_SEED/'orders.csv',products=W2_SEED/'products.csv',log_path=trace,a_demo_policy=False,vision_cache=a.cache,window_aware=True)
    results=[]
    with ctx as app:
        for t in tasks:
            image=image_file(file.parent,t['image_path'])
            # Relative project path is portable; replay does not need image on disk.
            try: image=image.resolve().relative_to(ROOT)
            except ValueError: image=image.resolve()
            state=initial_state(t['task_id'],t['query'],str(image))
            run=app.invoke_with_trace(state)
            s=run.state; gold_path=t['gold_path']
            observed=s['path_nodes'][0] if s['path_nodes'] else ''
            for rel,node in zip(s['path_rels'],s['path_nodes'][1:]): observed+=f' -[{rel}]-> {node}'
            row={'task_id':t['task_id'],'engine':run.engine,'mode':run.trace[0]['tool_mode'],'demo_policy':a.a_demo_policy,'decision':s['decision'],'gold_answer':t['gold_answer'],'answer_match':s['decision']==t['gold_answer'],'rule_ids':s['rule_ids'],'rule_evidence':s['rule_evidence'],'hops':s['hops'],'gold_hops':t['gold_hops'],'hops_match':s['hops']==t['gold_hops'],'path_match':path_matches(gold_path,s['path_nodes'],s['path_rels']),'observed_path':observed,'gold_path':gold_path,'reason':s['reason'],'error':s['error'],'order_info':s['order_info'],'run_id':run.run_id,'duration_ms':run.total_ms}
            calls=[c for rr in run.trace for c in rr['tool_calls']]
            scoreable=(row['mode']=='real-cache' and s['error'] in (None,'E02') and not any('exception_type' in c for c in calls) and any(c.get('tool')=='retrieve_policy' and c.get('meta',{}).get('source')=='neo4j-a3' and c.get('meta',{}).get('adapter')=='graph.week2.retrieval.retrieve' and c.get('meta',{}).get('query_failed') is False for c in calls))
            row['scoreable']=bool(scoreable)
            if not scoreable:
                row.update(answer_match=False,hops_match=False,path_match=False)
            results.append(row);print(json.dumps(row,ensure_ascii=False))
    grouped=read_runs(trace)
    replay_results=[]
    for runid,rows in grouped.items():
        h1,_=replay_once(rows);h2,_=replay_once(rows);assert h1==h2
        replay_results.append({'task_id':rows[0]['task_id'],'run_id':runid,'replay_1_sha256':h1,'replay_2_sha256':h2,'status':'PASS'})
    summary={'scope':'D provided tasks; check formal approval and environment','engine':results[0]['engine'],'as_of':a.as_of,'task_count':len(results),'answer_match':sum(r['answer_match'] for r in results),'hops_match':sum(r['hops_match'] for r in results),'path_match':sum(r['path_match'] for r in results),'trace_lines':sum(map(len,grouped.values())),'replay_pass':len(replay_results),'demo_policy':a.a_demo_policy,'error_count':sum(bool(r['error']) for r in results),'scoreable_count':sum(r['scoreable'] for r in results)}
    for name,content in [('results.json',results),('replay_results.json',replay_results),('summary.json',summary)]:
        (out/name).write_text(json.dumps(content,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
    return 0 if all(summary[k]==len(results) for k in ('answer_match','hops_match','path_match','replay_pass')) else 1
if __name__=='__main__': raise SystemExit(main())
