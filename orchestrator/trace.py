"""C-3 independent run context; JSONL contains actual visited nodes and tool calls."""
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

VERSION = 'week1-interface-v1.0-a-integrated'
_LOCK = Lock()

@dataclass
class RunContext:
    run_id: str = field(default_factory=lambda: uuid4().hex)
    trace: list = field(default_factory=list)


def digest(value):
    if isinstance(value, dict):
        return {k:digest(v) for k,v in value.items() if k not in ('raw_json','buyer_id')}
    if isinstance(value, (list, tuple)):
        return [digest(v) for v in value]
    return value


def append_jsonl(path, row):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    line = json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n'
    with _LOCK, path.open('a',encoding='utf-8') as f:
        f.write(line)

class AuditedGraph:
    """Capture actual arguments/results, including the rule detail lookup."""
    def __init__(self, delegate, calls):
        self.delegate, self.calls = delegate, calls
    def __call__(self, **params):
        call = {'tool':'retrieve_policy', 'params':deepcopy(params)}
        self.calls.append(call)
        result = self.delegate(**params)
        call['meta'] = digest(getattr(result, 'meta', {}))
        return result
    def lookup_rule_details(self, **params):
        call = {'tool':'lookup_rule_details', 'params':deepcopy(params)}
        self.calls.append(call)
        reader = getattr(self.delegate, 'lookup_rule_details', None)
        if not callable(reader):
            return None
        result = reader(**params)
        call['result'] = digest(result)
        return result


def trace_node(name, fn, tools, log_path=None):
    def wrapped(state, ctx):
        ts = time.time_ns()//1_000_000
        start = time.perf_counter_ns()
        inputs = deepcopy(digest(state))
        calls = []
        prior_error = state.get('error')
        skipped = bool(prior_error and name not in ('intent_route','decide'))
        try:
            def resolve_product(order_id):
                call={'tool':'resolve_product','params':{'order_id':order_id}}
                calls.append(call)
                result=tools.resolve_product(order_id)
                call['result']=result
                return result
            active = replace(tools, retrieve_policy=AuditedGraph(tools.retrieve_policy,calls),
                             resolve_product=resolve_product if callable(tools.resolve_product) else None)
            update = {} if skipped else fn(state,active)
            if not isinstance(update,dict) or not set(update) <= STATE_FIELDS:
                raise ValueError('node returned invalid State keys')
        except Exception as exc:
            code = prior_error if prior_error in ERROR_CODES else {'image_understand':E04,'order_query':E03}.get(name,E02)
            update = {'error':code}
            if name == 'intent_route': update['intent'] = '其他'
            if name == 'decide': update.update(decision='需人工',reason='裁决执行异常')
            calls.append({'exception_type':type(exc).__name__})
        if name == 'decide' and (prior_error or update.get('error')):
            update['decision'] = '需人工'
        row = {'task_id':state.get('task_id'), 'run_id':ctx.run_id,
               'node':name,'seq':len(ctx.trace)+1,'ts_in_ms':ts,
               'ts':datetime.fromtimestamp(ts/1000,timezone.utc).isoformat(),
               'duration_ms':round((time.perf_counter_ns()-start)/1_000_000),
               'input_digest':inputs,'output_digest':digest(update),
               'status':'error' if prior_error or update.get('error') else 'ok',
               'skipped':skipped,'version':VERSION,'tool_mode':tools.mode,'a_demo_policy':tools.a_demo_policy,'tool_calls':calls}
        if log_path is not None:
            append_jsonl(log_path,row)
        ctx.trace.append(row)
        return update
    return wrapped
