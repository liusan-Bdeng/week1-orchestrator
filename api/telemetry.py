"""编排节点的调用级计时。每次 /chat 使用独立的记录器。"""
import hashlib
import json
from contextvars import ContextVar
from functools import wraps
from inspect import iscoroutinefunction
from time import perf_counter_ns

from pydantic import BaseModel, Field


NODE_NAMES = ('image_understand', 'intent_route', 'graph_retrieve', 'order_query', 'decide')
current_trace = ContextVar('chat_node_trace', default=None)


class TraceRow(BaseModel, extra='allow'):
    task_id: str
    seq: int = Field(ge=1)
    node: str
    input_digest: str | dict
    output_digest: str | dict
    duration_ms: int = Field(ge=0)
    status: str
    error: str | None = None


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(',', ':'))
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


class NodeTrace:
    def __init__(self, task_id):
        self.task_id = task_id
        self.rows = []

    def start(self, name, inputs):
        return name, digest(inputs), perf_counter_ns()

    def finish(self, span, output, error=None):
        name, input_digest, start = span
        elapsed = (perf_counter_ns() - start) // 1_000_000
        if isinstance(output, dict):
            error = error or output.get('error')
        self.rows.append(TraceRow(
            task_id=self.task_id, seq=len(self.rows) + 1, node=name,
            input_digest=input_digest, output_digest=digest(output), duration_ms=elapsed,
            status='error' if error else 'ok', error=error,
        ))


def timed_node(func):
    """供普通 state -> state 节点使用，保留原函数签名、返回值和异常。"""
    def start(args):
        trace = current_trace.get()
        return (trace, trace.start(func.__name__, args)) if trace is not None else (None, None)

    @wraps(func)
    def sync(state, *args, **kwargs):
        trace, span = start(state)
        try:
            result = func(state, *args, **kwargs)
        except Exception:
            if trace is not None:
                trace.finish(span, None, 'node_exception')
            raise
        if trace is not None:
            trace.finish(span, result)
        return result

    @wraps(func)
    async def asynchronous(state, *args, **kwargs):
        trace, span = start(state)
        try:
            result = await func(state, *args, **kwargs)
        except Exception:
            if trace is not None:
                trace.finish(span, None, 'node_exception')
            raise
        if trace is not None:
            trace.finish(span, result)
        return result

    return asynchronous if iscoroutinefunction(func) else sync


def graph_callbacks(trace):
    """只订阅 LangGraph 外层业务节点，忽略同节点内部的工具回调。"""
    from langchain_core.callbacks import BaseCallbackHandler

    class NodeCallbacks(BaseCallbackHandler):
        run_inline = True

        def __init__(self):
            self.spans = {}

        def on_chain_start(self, serialized, inputs, *, run_id, metadata=None, name=None, **kwargs):
            if name in NODE_NAMES and name == (metadata or {}).get('langgraph_node'):
                self.spans[run_id] = trace.start(name, inputs)

        def on_chain_end(self, outputs, *, run_id, **kwargs):
            span = self.spans.pop(run_id, None)
            if span is not None:
                trace.finish(span, outputs)

        def on_chain_error(self, error, *, run_id, **kwargs):
            span = self.spans.pop(run_id, None)
            if span is not None:
                trace.finish(span, None, 'node_exception')

    return {'callbacks': [NodeCallbacks()]}
