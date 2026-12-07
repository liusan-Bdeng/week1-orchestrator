"""Real Neo4j runtime or explicitly selected E01/E04 outage demonstration."""
import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common.error_codes import E02
from orchestrator.graph import build_graph, offline_invoke
from orchestrator.state import initial_state
from orchestrator.tools.factory import ROOT, real_tools, unavailable_vision_tools, A_SEED, W2_SEED


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',required=True)
    p.add_argument('--query',required=True)
    p.add_argument('--task-id',default=None)
    p.add_argument('--mode',choices=['vision-unavailable','a-neo4j','real','real-cache'],default='real')
    p.add_argument('--snapshot',choices=['week1','week2'],default='week2')
    p.add_argument('--cache',help='真实 B 缓存（real-cache 必填）')
    p.add_argument('--offline-diagnostic',action='store_true',help='仅离线诊断，不使用 LangGraph')
    p.add_argument('--orders',help='A 模式订单 CSV（默认所选快照的 orders.csv）')
    p.add_argument('--as-of',help='A 模式签收天数参考日期 YYYY-MM-DD（必填）')
    p.add_argument('--a-demo-policy',action='store_true',help='已停用：保留旧参数用于报告配置错误')
    p.add_argument('--a-window-first',action='store_true',help='已停用：保留旧参数用于报告配置错误')
    p.add_argument('--queries-dir',help='W1 可覆盖查询目录；W2 固定 A 原始查询')
    p.add_argument('--recognizer',default='vision.damage_detector:recognize')
    p.add_argument('--rule-reader',help='可选覆盖规则详情模块:函数；默认使用 C 的 A Schema 读取器')
    p.add_argument('--trace',default=str(ROOT/'logs/trace.jsonl'))
    p.add_argument('--mermaid',help='导出真实 LangGraph Mermaid')
    args=p.parse_args(argv)
    driver=None
    try:
        if args.offline_diagnostic and (args.mode != 'vision-unavailable' or args.mermaid):
            raise ValueError('离线诊断仅支持 vision-unavailable')
        if args.a_window_first or args.a_demo_policy:
            raise ValueError('未会签演示策略已停用')
        seed=W2_SEED if args.snapshot=='week2' else A_SEED
        if args.mode in ('real','a-neo4j','real-cache'):
            tools,driver=real_tools(args.orders or seed/'orders.csv',args.queries_dir,args.recognizer,args.rule_reader,
                                    as_of=args.as_of,mode=args.mode,a_demo_policy=args.a_demo_policy,products=seed/'products.csv',
                                    vision_cache=args.cache,window_aware=args.snapshot=='week2',a_window_first=args.a_window_first)
        elif args.mode == 'vision-unavailable':
            if args.cache or args.queries_dir or args.rule_reader:
                raise ValueError('视觉不可用演示不读取缓存或图谱；真实图谱另行验收')
            tools=unavailable_vision_tools(as_of=args.as_of,seed_dir=seed,orders=args.orders,a_demo_policy=args.a_demo_policy,a_window_first=args.a_window_first)
        else:
            if args.a_demo_policy: raise ValueError('演示策略仅适用于 A 模式')
            raise ValueError("非法工具模式")
        image=Path(args.image)
        if not image.is_absolute() and not image.exists():
            image=ROOT/image
        data=initial_state(args.task_id or uuid4().hex,args.query,str(image))
        if args.offline_diagnostic:
            run=offline_invoke(data,tools,args.trace,with_trace=True)
        else:
            app=build_graph(tools,args.trace)
            if args.mermaid:
                target=Path(args.mermaid); target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text(app.get_graph().draw_mermaid(),encoding='utf-8')
            run=app.invoke_with_trace(data)
        print(f'engine: {run.engine}; mode: {args.mode}; a_demo_policy: {args.a_demo_policy}; a_window_first: {args.a_window_first}')
        for row in run.trace:
            print(f"[{row['seq']}] {row['node']} {row['status']} {row['duration_ms']} ms"+(' (skipped)' if row['skipped'] else ''))
        print('model: '+json.dumps((run.state.get('image_result') or {}).get('model'),ensure_ascii=False))
        for k in ('decision','rule_ids','hops','rule_evidence','order_info','reason','error'):
            print(f'{k}: '+json.dumps(run.state.get(k),ensure_ascii=False))
        print(f'run_id: {run.run_id}\ntotal_ms: {run.total_ms}')
        return 0
    except Exception as exc:
        # Infrastructure errors lack their own frozen code; provisional E02 at CLI boundary.
        print(f'decision: 需人工\nrule_ids: []\nhops: 0\nerror: {E02}\nreason: 启动或运行配置失败 ({type(exc).__name__})',file=sys.stderr)
        print('请检查依赖、连接配置及 A/B 文件；此项不是正常业务裁决。',file=sys.stderr)
        return 2
    finally:
        if driver is not None:
            driver.close()

if __name__=='__main__':
    raise SystemExit(main())
