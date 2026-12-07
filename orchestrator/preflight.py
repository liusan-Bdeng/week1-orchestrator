"""Read-only cross-team readiness report. Never supplies gold fields to runtime."""
import argparse, csv, json, re
from pathlib import Path
from collections import Counter
from .nodes.order_query import ORDER_ID_PATTERN, valid_order_info
from .nodes.order_query import ASeedOrderTool
from .tools.factory import W2_SEED
from .tools.vision_tool import CachedRecognizer
from eval.task_paths import image_file
from eval.validate import validate


def inspect_inputs(tasks_file, orders_file, cache_file, *, as_of=None):
    tasks=json.loads(Path(tasks_file).read_text(encoding='utf-8-sig'))
    with Path(orders_file).open(encoding='utf-8-sig',newline='') as f:
        orders={r['order_id']:r for r in csv.DictReader(f)}
    order_tool=ASeedOrderTool(orders_file,W2_SEED/'products.csv',as_of) if as_of else None
    errors,_=validate(tasks,str(Path(tasks_file).resolve().parent),False)
    if len(tasks)!=20: errors.append('expected exactly 20 tasks')
    try:
        cached=CachedRecognizer(cache_file)
        entries=cached.labels
    except (ValueError,OSError):
        cached=None; entries={}
    rows=[]
    for t in tasks:
        image=image_file(Path(tasks_file).parent,t['image_path'])
        ids=set(ORDER_ID_PATTERN.findall(t['query']))
        oid=next(iter(ids)) if len(ids)==1 else None
        entry=entries.get(image.name,{})
        cache_ok=False
        if cached and image.is_file():
            try:
                value=cached(str(image)); cache_ok=value.get('error') is None
            except Exception: pass
        order_ok=oid in orders
        fact=None
        try:
            fact=order_tool(oid) if order_ok and order_tool else None
            order_ready=valid_order_info(fact)
        except (ValueError,TypeError): order_ready=False
        expected_product=next((n.split(':',1)[1] for n in t.get('gold_path',[]) if isinstance(n,str) and n.startswith('Product:')),None)
        # Compare explicitly stated Arabic-number days only; never derive order facts from text.
        match=re.search(r'签收(?:已经|正好)?\s*(?:第\s*)?(\d+)\s*天',t['query'])
        query_days=int(match.group(1)) if match else None
        product_match=(fact['product_id']==expected_product) if order_ready and expected_product else None
        days_match=(fact['signed_days']==query_days) if order_ready and query_days is not None else None
        rows.append({'order_gold_product_match':product_match,'order_query_days_match':days_match,'order_signed_days':fact['signed_days'] if order_ready else None,'query_signed_days':query_days,'task_id':t['task_id'],'order_id':oid,'order_present':order_ok,'order_ready':order_ready,'image':t['image_path'],'image_present':image.is_file(), 'cache_source':entry.get('source') if isinstance(entry,dict) else None,'cache_ready':cache_ok})
    result={'scope':'formal inputs only; no inference or scoring','task_count':len(tasks),'as_of':as_of,'order_ready':sum(x['order_ready'] for x in rows),'order_matches':sum(x['order_present'] for x in rows),'images_present':sum(x['image_present'] for x in rows),'cache_ready':sum(x['cache_ready'] for x in rows),'cache_entry_count':len(entries),'cache_sources':dict(Counter(v.get('source','unknown') for v in entries.values() if isinstance(v,dict))), 'schema_errors':errors,'rows':rows}
    result['order_conflicts']=[x['task_id'] for x in rows if x['order_gold_product_match'] is False or x['order_query_days_match'] is False]
    result['ready']=not errors and not result['order_conflicts'] and len(rows)==20 and all(x['order_ready'] and x['image_present'] and x['cache_ready'] for x in rows)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tasks',default='eval/tasks.json');p.add_argument('--orders',default=str(W2_SEED/'orders.csv'));p.add_argument('--cache',default='vision/cache/labels.json');p.add_argument('--as-of',help='D/F 确认的业务基准日 YYYY-MM-DD；不指定时只核对订单号');p.add_argument('--out',default='logs/week2_preflight.json');a=p.parse_args()
    r=inspect_inputs(Path(a.tasks),Path(a.orders),Path(a.cache),as_of=a.as_of);out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:v for k,v in r.items() if k!='rows'},ensure_ascii=False,indent=2));print('report:',out);return 0 if r['ready'] else 2
if __name__=='__main__': raise SystemExit(main())
