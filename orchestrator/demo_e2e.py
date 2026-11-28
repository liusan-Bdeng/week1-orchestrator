"""C-4 CLI: real LangGraph + mock tools by default; --mode real uses A/B tools."""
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
from orchestrator.tools.factory import ROOT, mock_tools, real_tools, a_seed_tools, A_SEED


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',required=True)
    p.add_argument('--query',required=True)
    p.add_argument('--task-id',default=None)
    p.add_argument('--mode',choices=['mock','a-seed','a-neo4j','real'],default='mock')
    p.add_argument('--offline-diagnostic',action='store_true',help='仅离线诊断，不使用 LangGraph')
    p.add_argument('--orders',help='A 模式订单 CSV（默认 graph/seed/orders.csv）')
    p.add_argument('--as-of',help='A 模式签收天数参考日期 YYYY-MM-DD（必填）')
    p.add_argument('--a-demo-policy',action='store_true',help='仅演示：假设标签命中即满足文字标准；待会签')
    p.add_argument('--queries-dir',default=str(ROOT/'graph/queries'))
    p.add_argument('--recognizer',default='vision.damage_detector:recognize')
    p.add_argument('--rule-reader',help='可选覆盖规则详情模块:函数；默认使用 C 的 A Schema 读取器')
    p.add_argument('--trace',default=str(ROOT/'logs/trace.jsonl'))
    p.add_argument('--mermaid',help='导出真实 LangGraph Mermaid')
    args=p.parse_args(argv)
    driver=None
    try:
        if args.offline_diagnostic and (args.mode not in ('mock','a-seed') or args.mermaid):
            raise ValueError('离线诊断仅支持 mock 或 a-seed')
        if args.mode in ('real','a-neo4j'):
            tools,driver=real_tools(args.orders,args.queries_dir,args.recognizer,args.rule_reader,
                                    as_of=args.as_of,mode=args.mode,a_demo_policy=args.a_demo_policy)
        elif args.mode=='a-seed':
            tools=a_seed_tools(as_of=args.as_of,orders=args.orders,a_demo_policy=args.a_demo_policy)
        else:
            if args.a_demo_policy: raise ValueError('演示策略仅适用于 A 模式')
            tools=mock_tools()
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
        print(f'engine: {run.engine}; mode: {args.mode}; a_demo_policy: {args.a_demo_policy}')
        for row in run.trace:
            print(f"[{row['seq']}] {row['node']} {row['status']} {row['duration_ms']} ms"+(' (skipped)' if row['skipped'] else ''))
        for k in ('decision','rule_ids','hops','reason','error'):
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
