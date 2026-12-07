"""C-1 five explicit LangGraph nodes; run metadata never enters business State."""
import time
from dataclasses import dataclass
from .state import AgentState, NODE_ORDER, initial_state, STATE_FIELDS
from .nodes.image_understand import image_understand_with_tools
from .nodes.intent_route import intent_route_delta
from .nodes.order_query import order_query_with_tools
from .nodes.graph_retrieve import graph_retrieve_with_tools
from .nodes.decide import decide_with_tools
from .trace import trace_node, RunContext, append_run


def _intent_route_adapter(state, tools=None):
    return intent_route_delta(state, tools)

NODE_FUNCTIONS = dict(zip(NODE_ORDER, (image_understand_with_tools,
    _intent_route_adapter, graph_retrieve_with_tools, order_query_with_tools, decide_with_tools)))
FUNCTIONS = tuple(NODE_FUNCTIONS[name] for name in NODE_ORDER)

@dataclass
class RunResult:
    state: dict
    trace: list
    run_id: str
    total_ms: int
    engine: str


def _prepare(state):
    if not set(state) <= STATE_FIELDS:
        raise ValueError('输入含非 v1.1 State 字段')
    base = initial_state(state['task_id'], state['query'], state.get('image_path'))
    return {**base, **state}

class Workflow:
    """Facade keeps app.invoke() returning the 16-field State; trace is separate."""
    def __init__(self, compiled, log_path):
        self.compiled = compiled
        self.log_path = log_path
    def invoke_with_trace(self, state, *, order_id=None):
        ctx = RunContext(order_id=order_id)
        data = _prepare(state)
        start = time.perf_counter_ns()
        output = self.compiled.invoke(data, context=ctx)
        total = round((time.perf_counter_ns()-start)/1_000_000)
        append_run(self.log_path, ctx.trace)
        return RunResult(output, ctx.trace, ctx.run_id, total, 'LangGraph')
    def invoke(self, state):
        return self.invoke_with_trace(state).state
    def get_graph(self):
        return self.compiled.get_graph()


def build_graph(tools=None, log_path=None):
    """Compile the genuine LangGraph 0.6 graph; no automatic offline fallback."""
    from langgraph.graph import StateGraph, START, END
    from langgraph.runtime import Runtime
    if tools is None:
        raise ValueError("build_graph 必须显式注入工具；生产请用 orchestrator.service.open_runtime")
    builder = StateGraph(AgentState, context_schema=RunContext)
    def bind(name, fn):
        traced = trace_node(name, fn, tools, log_path)
        def node(state: AgentState, runtime: Runtime[RunContext]) -> dict:
            return traced(state, runtime.context)
        return node
    for name in NODE_ORDER:
        builder.add_node(name, bind(name, NODE_FUNCTIONS[name]))
    builder.add_edge(START,NODE_ORDER[0])
    for a,b in zip(NODE_ORDER,NODE_ORDER[1:]):
        builder.add_edge(a,b)
    builder.add_edge(NODE_ORDER[-1],END)
    return Workflow(builder.compile(), log_path)


def run_workflow(task_id, query, image_path=None, *, tools=None, log_path=None, app=None,
                 with_trace=False, order_id=None, product_id=None):
    app = app if app is not None else build_graph(tools,log_path)
    data = initial_state(task_id,query,image_path)
    if product_id is not None:
        data['product_id'] = product_id
    if order_id is not None:
        run = app.invoke_with_trace(data, order_id=order_id)
        return run if with_trace else run.state
    return app.invoke_with_trace(data) if with_trace else app.invoke(data)


def offline_invoke(state, tools=None, log_path=None, *, with_trace=False, order_id=None):
    """Explicit diagnostic only; invokes the same internal nodes without LangGraph."""
    current = _prepare(state)
    if tools is None:
        raise ValueError("offline_invoke 必须显式传入工具")
    ctx = RunContext(order_id=order_id)
    start = time.perf_counter_ns()
    for name, fn in zip(NODE_ORDER, FUNCTIONS):
        current.update(trace_node(name,fn,tools,log_path)(current,ctx))
    total = round((time.perf_counter_ns()-start)/1_000_000)
    append_run(log_path, ctx.trace)
    run = RunResult(current,ctx.trace,ctx.run_id,total,'offline-diagnostic')
    return run if with_trace else run.state
