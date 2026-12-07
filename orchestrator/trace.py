"""C2-4: five trace rows, stable snapshots, and recorded tool I/O for replay.
Business state stays at 16 fields; replay excludes runtime timings and raw model text.
"""
import hashlib
import math
import json
import time
from datetime import datetime, timezone
from dataclasses import dataclass, field, replace
from copy import deepcopy
from pathlib import Path
from threading import Lock
from uuid import uuid4
from common.error_codes import E02, E03, E04
from .errors import ERROR_CODES
from .state import STATE_FIELDS
from .nodes.image_understand import check_image
from .tools.contracts import Retrieval

VERSION = 'week2-c-v1.1-r4'
_LOCK = Lock()

@dataclass
class RunContext:
    run_id: str = field(default_factory=lambda: uuid4().hex)
    trace: list = field(default_factory=list)
    order_id: str | None = None


def digest(value):
    if isinstance(value, dict):
        return {k: digest(v) for k,v in value.items() if k not in ('raw_json','buyer_id')}
    if isinstance(value, (list, tuple)):
        return [digest(v) for v in value]
    if isinstance(value,float) and not math.isfinite(value): return '[non-finite]'
    return value


def sha(value):
    return hashlib.sha256(json.dumps(digest(value),ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def append_jsonl(path, row):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    line = json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n'
    with _LOCK, path.open('a',encoding='utf-8') as f:
        f.write(line)


def audited(calls, name, fn, params, invoke):
    call={'tool':name,'params':deepcopy(digest(params))}
    calls.append(call)
    try:
        value=invoke(fn)
        if isinstance(value, Retrieval):
            call['result']=deepcopy(digest(value.path)); call['meta']=deepcopy(digest(value.meta)); call['kind']='retrieval'
        else:
            call['result']=deepcopy(digest(value))
        return value
    except Exception as exc:
        call['exception_type']=type(exc).__name__
        code=getattr(exc,'code',None)
        if code in ERROR_CODES: call['error']=code
        raise


class AuditedGraph:
    def __init__(self, delegate, calls):
        self.delegate, self.calls = delegate, calls
    def __call__(self, **params):
        return audited(self.calls,'retrieve_policy',self.delegate,params,lambda f:f(**params))
    def lookup_rule_details(self, **params):
        reader=getattr(self.delegate,'lookup_rule_details',None)
        return audited(self.calls,'lookup_rule_details',reader,params,lambda f:f(**params) if callable(f) else None)


OWNED = {
 'image_understand': {'image_result','error'},
 'intent_route': {'intent','product_id','error'},
 'graph_retrieve': {'category_id','path_nodes','path_rels','hops','rule_ids','rule_evidence','error'},
 'order_query': {'order_info','error'},
 'decide': {'decision','reason','error'},
}

def trace_node(name, fn, tools, log_path=None):
    def wrapped(state, ctx):
        ts = time.time_ns()//1_000_000
        start = time.perf_counter_ns()
        inputs = deepcopy(digest(state))
        calls = []
        prior_error = state.get('error')
        skipped = bool(prior_error and name not in ('intent_route','decide'))
        try:
            def unary(tool_name, delegate, key):
                return lambda val: audited(calls,tool_name,delegate,{key:val},lambda f:f(val))
            active=replace(tools, request_order_id=ctx.order_id,
                retrieve_policy=AuditedGraph(tools.retrieve_policy,calls),
                resolve_product=unary('resolve_product',tools.resolve_product,'order_id') if callable(tools.resolve_product) else None,
                lookup_order=unary('lookup_order',tools.lookup_order,'order_id'),
                recognize=unary('recognize',tools.recognize,'image_path'),
                image_check=unary('image_check',tools.image_check or check_image,'image_path'))
            update = {} if skipped else fn(state,active)
            if not isinstance(update,dict) or not set(update) <= STATE_FIELDS & OWNED[name]:
                raise ValueError('node returned invalid State keys')
        except Exception as exc:
            code = prior_error if prior_error in ERROR_CODES else {'image_understand':E04,'order_query':E03}.get(name,E02)
            update = {'error':code}
            if name == 'graph_retrieve': update.update(path_nodes=[],path_rels=[],hops=0,rule_ids=[],rule_evidence=None,category_id=None)
            if name == 'order_query': update['order_info']=None
            if name == 'image_understand': update['image_result']=None
            if name == 'intent_route': update['intent'] = '其他'
            if name == 'decide': update.update(decision='需人工',reason='裁决执行异常')
            calls.append({'exception_type':type(exc).__name__})
        if name == 'decide' and (prior_error or update.get('error')):
            update['decision'] = '需人工'
        outputs=deepcopy(digest(update))
        row = {'task_id':state.get('task_id'), 'run_id':ctx.run_id,
               'node':name,'seq':len(ctx.trace)+1,'ts_in_ms':ts,
               'ts':datetime.fromtimestamp(ts/1000,timezone.utc).isoformat(),
               'duration_ms':0,
               'input_digest':inputs,'output_digest':outputs,
               'input_sha256':sha(inputs),'output_sha256':sha(outputs),
               'status':'error' if prior_error or update.get('error') else 'ok',
               'error':prior_error or update.get('error'),
               'skipped':skipped,'version':VERSION,'tool_mode':tools.mode,'a_demo_policy':tools.a_demo_policy,
               'resolve_product_enabled':callable(tools.resolve_product),'a_window_first':tools.a_window_first,'tool_calls':calls}
        # Buffer each invocation; graph.py writes all five lines in one locked append.
        if ctx.order_id is not None:
            row['request_order_id'] = ctx.order_id
        if tools.window_aware:
            row['window_aware'] = True
        # Include digest/hash/record creation in node instrumentation time.
        row['duration_ms'] = round((time.perf_counter_ns()-start)/1_000_000)
        ctx.trace.append(row)
        return update
    return wrapped


def append_run(path, rows):
    if path is None: return
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    lines=''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in rows)
    with _LOCK, path.open('a',encoding='utf-8') as f: f.write(lines)
