"""C-3 check real measurements, including strict <20% tolerance; never adjust data."""
import argparse
import json
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import sys
if __package__ in (None, ""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from orchestrator.state import NODE_ORDER

REQUIRED={'task_id','run_id','node','seq','ts_in_ms','ts','duration_ms','input_digest','output_digest','status'}

def check(trace_path,summary_path, *, structure_only=False):
    runs=defaultdict(list)
    for line in Path(trace_path).read_text(encoding='utf-8').splitlines():
        row=json.loads(line); assert REQUIRED <= row.keys()
        runs[row['run_id']].append(row)
    assert len(runs)>=3
    summaries={s['run_id']:s for s in json.loads(Path(summary_path).read_text(encoding='utf-8'))}
    failures=[]
    for run_id,rows in runs.items():
        assert len(rows)==5 and len({r['task_id'] for r in rows})==1
        assert [r['seq'] for r in rows]==list(range(1,6))
        assert [r['node'] for r in rows]==list(NODE_ORDER)
        for r in rows:
            assert type(r['duration_ms']) is int and r['duration_ms']>=0
            assert type(r['ts_in_ms']) is int and r['status'] in ('ok','error')
            assert datetime.fromisoformat(r['ts']).tzinfo is not None
        s=summaries[run_id]; total=s['total_ms']; summed=sum(r['duration_ms'] for r in rows)
        assert type(total) is int and total>=0 and s['task_id']==rows[0]['task_id'] and summed==s['node_sum_ms']
        err=abs(summed-total)/total if total else None
        print(f"{s['task_id']} ({s['engine']}): node_sum={summed} ms, total={total} ms, error="+('undefined' if err is None else f'{err:.2%}'))
        if err is None or err>=0.2: failures.append(run_id)
    print(f'结构检查 PASS: {len(runs)} runs, {sum(map(len,runs.values()))} rows')
    if failures:
        print('耗时检查 FAIL: '+str(len(failures))+' runs; 保留真实测量，需真实调用复测')
    else: print('耗时检查 PASS (<20%)')
    if structure_only:
        print("W2 结构验收模式：耗时仍按原值报告；离线重放需另行检查。")
    return structure_only or not failures

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--trace',default='logs/trace_sample.jsonl');p.add_argument('--summary',default='logs/run_summary.json');p.add_argument('--structure-only',action='store_true',help='仅 C2-4 结构判定；仍报告原始耗时，不能作为 W1 耗时 PASS');a=p.parse_args()
    raise SystemExit(0 if check(a.trace,a.summary,structure_only=a.structure_only) else 1)
