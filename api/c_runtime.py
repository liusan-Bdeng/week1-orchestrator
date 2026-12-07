"""Share C's v1.1 graph and Neo4j driver across local API requests."""
import os
import re
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from threading import Lock

from orchestrator import service
from orchestrator.nodes.intent_route import PRODUCT_ID_PATTERN
from orchestrator.nodes.order_query import ORDER_ID_PATTERN


ROOT = Path(__file__).resolve().parents[1]
NATIVE_TARGET = 'orchestrator.service:chat'


class RuntimeUnavailable(Exception):
    pass


class InputMismatch(Exception):
    pass


def runtime_options():
    version = os.getenv('GRAPH_SEED_VERSION', 'week2')
    mode = os.getenv('CHAT_TOOL_MODE', 'real')
    if version not in ('week1', 'week2') or mode not in ('real-cache', 'real'):
        raise RuntimeUnavailable('请核对 GRAPH_SEED_VERSION 和 CHAT_TOOL_MODE 的配置。')
    seed = ROOT / ('graph/week2/seed' if version == 'week2' else 'graph/seed')
    queries = ROOT / ('graph/week2/queries' if version == 'week2' else 'graph/queries')
    orders = Path(os.getenv('C_ORDERS_CSV') or seed / 'orders.csv')
    cache = Path(os.getenv('C_VISION_CACHE') or ROOT / 'vision/cache/labels.json')
    products = seed / 'products.csv'
    files = [orders, products, *(queries / f'q_rule_{i}.cypher' for i in (1, 2, 3))]
    if version == 'week2':
        files.extend([queries / 'q_window.cypher', queries / 'q_evidence.cypher'])
    if mode == 'real-cache':
        files.append(cache)
    missing = [str(p) for p in files if not p.is_file()]
    as_of = os.getenv('ORDER_AS_OF', '').strip()
    try:
        date.fromisoformat(as_of)
    except ValueError:
        missing.append('ORDER_AS_OF（订单快照的评测基准日 YYYY-MM-DD）')
    if missing:
        raise RuntimeUnavailable('正式运行缺少有效输入：' + '、'.join(missing))
    return dict(as_of=as_of, orders=orders, products=products, queries_dir=queries,
                vision_cache=cache if mode == 'real-cache' else None, demo_vision=mode == 'demo',
                window_aware=version == 'week2', a_demo_policy=False, log_path=None)


class TeamRuntime:
    """Initialize on demand so a missing dependency never disables /health."""
    def __init__(self):
        self._resources = ExitStack()
        self._lock = Lock()
        self._graph = None

    def close(self):
        with self._lock:
            self._resources.close()
            self._graph = None

    def __call__(self, state):
        # Keep the original query, including for first-week multipart callers.
        query = state['query']
        order_ids = set(ORDER_ID_PATTERN.findall(query))
        if state.get('order_id') and order_ids and order_ids != {state['order_id']}:
            raise InputMismatch('order_id 与 query 中的订单号不一致。')
        if state.get('product_id'):
            ids = set(PRODUCT_ID_PATTERN.findall(query)) | set(re.findall(r'(?<![\w-])P\d{3}(?![A-Za-z0-9_-])', query, re.I | re.ASCII))
            if ids and {p.upper() for p in ids} != {state['product_id'].upper()}:
                raise InputMismatch('product_id 与 query 中的商品编号不一致。')
        with self._lock:
            if self._graph is None:
                options = runtime_options()
                try:
                    self._graph = self._resources.enter_context(service.open_runtime(**options))
                except Exception as exc:
                    raise RuntimeUnavailable('C 编排初始化失败，请核对 Neo4j 连接、订单 CSV、查询模板及标签缓存。'
                                             f'（{type(exc).__name__}）') from None
            graph = self._graph
        return service.chat(graph, task_id=state['task_id'], query=query, image_path=state['image_path'],
                            order_id=state.get('order_id'), product_id=state.get('product_id'))
