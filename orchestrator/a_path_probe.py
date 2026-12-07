"""Read-only real Neo4j probe; no visual inference, no Gold as input."""
import argparse
import json
from pathlib import Path
from .tools.factory import W2_SEED, real_tools
from .state import DAMAGE_PRIORITY


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--product-id',required=True)
    p.add_argument('--damage-type',choices=DAMAGE_PRIORITY,help='人工输入检索条件（非模型输出）')
    p.add_argument('--signed-days',type=int,help='显式图谱查询参数（非订单事实）')
    p.add_argument('--as-of',default='2026-11-28')
    p.add_argument('--out',default='logs/manual/neo4j_probe.json')
    args=p.parse_args(argv)
    if args.signed_days is not None and args.signed_days<0: p.error('signed-days 不得为负')
    tools,driver=real_tools(orders=W2_SEED/'orders.csv',products=W2_SEED/'products.csv',as_of=args.as_of,window_aware=True)
    try:
        graph=tools.retrieve_policy
        r=graph(product_id=args.product_id,damage_type=args.damage_type,signed_days=args.signed_days)
        assert r.meta['source']=='neo4j-a3' and not r.meta['query_failed']
        path={k:r.path[k] for k in ('path_nodes','path_rels','hops','rule_ids')}
        details=graph.lookup_rule_details(product_id=args.product_id,path=path) if path['hops'] else None
        report={'scope':'real Neo4j query only; explicit query conditions, not visual inference or Gold',
                'input':vars(args),'path':r.path,'query_meta':r.meta,'rule_details':details}
        out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
        text=json.dumps(report,ensure_ascii=False,indent=2)
        out.write_text(text+'\n',encoding='utf-8'); print(text)
        return 0
    finally:
        driver.close()


if __name__=='__main__': raise SystemExit(main())
