"""Replay a W2 invocation using captured tool responses, without image/Neo4j/model I/O.
Run the same node implementations, not a merge of recorded output deltas.
"""
import argparse
import json
from pathlib import Path
from copy import deepcopy
from collections import defaultdict, deque
from .state import NODE_ORDER
from .trace import sha, digest, VERSION
from .graph import offline_invoke
from .tools.contracts import ToolSet, Retrieval
from .errors import ToolFailure


def read_runs(path):
    grouped=defaultdict(list)
    for i,line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(),1):
        if not line.strip(): raise ValueError(f'第{i}行为空')
        row=json.loads(line); grouped[row['run_id']].append(row)
    if not grouped: raise ValueError('轨迹文件为空')
    for run, rows in grouped.items():
        if [r['seq'] for r in rows]!=list(range(1,6)) or [r['node'] for r in rows]!=list(NODE_ORDER):
            raise ValueError(f'{run}: seq/node 不连续')
        if len({r['task_id'] for r in rows})!=1 or len({r['tool_mode'] for r in rows})!=1 or len({r['a_demo_policy'] for r in rows})!=1 or len({r['resolve_product_enabled'] for r in rows})!=1 or len({r.get('a_window_first',False) for r in rows})!=1:
            raise ValueError(f'{run}: 元数据不一致')
        for r in rows:
            if r['version']!=VERSION or type(r['duration_ms']) is not int or r['duration_ms']<0 or r['status'] not in ('ok','error'):
                raise ValueError(f'{run}: 非 W2 轨迹/字段非法')
            for side in ('input','output'):
                if sha(r[f'{side}_digest'])!=r[f'{side}_sha256']:
                    raise ValueError(f'{run}: seq={r["seq"]} {side} digest 校验失败')
    return grouped


class RecordedTools:
    def __init__(self, rows):
        self.calls=deque(deepcopy(c) for r in rows for c in r['tool_calls'] if 'tool' in c)
        self.mismatch=[]
    def take(self,name,params):
        if not self.calls or self.calls[0]['tool']!=name or self.calls[0]['params']!=params:
            msg=f'工具调用次序/参数不同：{name} {params}'
            self.mismatch.append(msg); raise ToolFailure(msg)
        c=self.calls.popleft()
        if 'exception_type' in c:
            if c['exception_type']=='TimeoutError': raise TimeoutError()
            raise ToolFailure('recorded failure',c.get('error'))
        value=deepcopy(c.get('result'))
        if name=='recognize' and isinstance(value,dict): value['raw_json']='[redacted during replay]'
        if c.get('kind')=='retrieval': return Retrieval(value,c['meta'])
        return value
    def image_check(self,path): return self.take('image_check',{'image_path':path})
    def recognize(self,path): return self.take('recognize',{'image_path':path})
    def resolve_product(self,order_id): return self.take('resolve_product',{'order_id':order_id})
    def lookup_order(self,order_id): return self.take('lookup_order',{'order_id':order_id})
    def __call__(self,**params): return self.take('retrieve_policy',params)
    def lookup_rule_details(self,**params): return self.take('lookup_rule_details',params)


def replay_once(rows):
    rec=RecordedTools(rows); r=rows[0]
    tools=ToolSet(rec.recognize,rec.lookup_order,rec,r['tool_mode'],
                  rec.resolve_product if r['resolve_product_enabled'] else None,r['a_demo_policy'],rec.image_check,
                  window_aware=r.get('window_aware', False), a_window_first=r.get('a_window_first',False))
    run=offline_invoke(deepcopy(r['input_digest']),tools,with_trace=True,order_id=r.get('request_order_id'))
    if rec.calls or rec.mismatch:
        raise ValueError(f'{r["run_id"]}: 录制工具未完整消费/参数不符 {rec.mismatch}')
    for expected,actual in zip(rows,run.trace):
        for key in ('input_sha256','output_sha256','status','skipped','error'):
            if expected[key]!=actual[key]:
                raise ValueError(f'{r["run_id"]} seq={expected["seq"]}: {key} 不一致')
    return sha(run.state),digest(run.state)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trace',default='logs/trace_sample.jsonl');p.add_argument('--task-id');p.add_argument('--run-id');p.add_argument('--out');a=p.parse_args(argv)
    try:
        results=[]
        for run_id,rows in read_runs(a.trace).items():
            if a.run_id and run_id!=a.run_id or a.task_id and rows[0]['task_id']!=a.task_id: continue
            x,state=replay_once(rows);y,_=replay_once(rows)
            if x!=y: raise ValueError('两次重放不一致')
            row={'task_id':rows[0]['task_id'],'run_id':run_id,'seq':[1,2,3,4,5],'replay_1_sha256':x,'replay_2_sha256':y,'decision':state['decision'],'status':'PASS'}
            print(json.dumps(row,ensure_ascii=False));results.append(row)
        if not results: raise ValueError('未匹配 task/run')
        if a.out: Path(a.out).write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[PASS] {len(results)} 次原始调用，每次离线重放 2 次，5 节点摘要一致')
        return 0
    except Exception as exc:
        print(f'[FAIL] {exc}');return 1
if __name__=='__main__': raise SystemExit(main())
