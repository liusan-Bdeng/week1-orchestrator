"""E2-1 integration boundary: C's LangGraph runtime, not another /chat implementation."""
from contextlib import contextmanager
from .graph import build_graph, run_workflow
from .tools.factory import real_tools, W2_SEED


@contextmanager
def open_runtime(*, log_path='logs/trace.jsonl', as_of=None, orders=None,
                 products=None, queries_dir=None, a_demo_policy=False, recognizer='vision.damage_detector:recognize',
                 vision_cache=None, demo_vision=False, window_aware=True):
    """Use one driver per app with an explicitly selected vision provider."""
    if demo_vision:
        raise ValueError('模拟视觉模式已停用')
    mode = 'real'
    if vision_cache is not None:
        mode = 'real-cache'
    if window_aware:
        orders=orders or W2_SEED/'orders.csv'
        products=products or W2_SEED/'products.csv'
    tools, driver = real_tools(orders=orders, products=products, queries_dir=queries_dir,
                               as_of=as_of, recognizer=recognizer, a_demo_policy=a_demo_policy,
                               mode=mode, vision_cache=vision_cache, window_aware=window_aware)
    try:
        yield build_graph(tools, log_path)
    finally:
        driver.close()


def chat(app, *, task_id, query, image_path, order_id=None, product_id=None):
    """E saves base64 to an image file; pass path here; return JSON-ready result."""
    run=run_workflow(task_id,query,image_path,app=app,with_trace=True,
                     order_id=order_id,product_id=product_id)
    s=run.state
    return {'task_id':s['task_id'],'decision':s['decision'],'reason':s['reason'],
            'rule_ids':s['rule_ids'],'hops':s['hops'],'rule_evidence':s['rule_evidence'],'model':(s.get('image_result') or {}).get('model'),'error':s['error'],
            'reasoning':{'path_nodes':s['path_nodes'],'path_rels':s['path_rels'], 'rule_evidence':s['rule_evidence'], 'reason':s['reason']},
            'run_id':run.run_id,'duration_ms':run.total_ms,'trace':run.trace}
