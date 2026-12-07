"""Real Neo4j, order-only CSV, and explicit vision unavailability."""
import os
from pathlib import Path
from .contracts import ToolSet
from .graph_tool import Neo4jGraphTool
from .vision_tool import configured_recognizer, vision_unavailable, CachedRecognizer
from ..nodes.order_query import ASeedOrderTool

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT/'orchestrator'/'fixtures'
A_SEED = ROOT/'graph'/'seed'
W2_SEED = ROOT/'graph'/'week2'/'seed'


def a_order_tool(orders, products, as_of):
    if not as_of:
        raise ValueError('A 模式必须显式指定 --as-of YYYY-MM-DD')
    return ASeedOrderTool(orders, products, as_of)


def unavailable_vision_tools(*, as_of, seed_dir=W2_SEED, orders=None, a_demo_policy=False, a_window_first=False):
    """Only the explicit E01/E04 path. No graph substitute, no model inference.

    The image node fails first; the normal graph/order processing is skipped by
    the existing workflow. Intent may still resolve the order's product ID.
    """
    if a_demo_policy or a_window_first:
        raise ValueError('未会签演示策略已停用')
    seed_dir = Path(seed_dir)
    order = a_order_tool(orders or seed_dir/'orders.csv', seed_dir/'products.csv', as_of)
    return ToolSet(vision_unavailable, order, None, 'vision-unavailable', order.resolve_product,
                   window_aware=seed_dir.resolve()==W2_SEED.resolve())


def real_tools(orders=None, queries_dir=None, recognizer='vision.damage_detector:recognize', rule_reader=None,
               *, as_of=None, products=None, mode='real', a_demo_policy=False, vision_cache=None,
               window_aware=False, a_window_first=False):
    from dotenv import load_dotenv
    from importlib import import_module
    from neo4j import GraphDatabase
    if mode not in ('a-neo4j','real','real-cache'):
        raise ValueError('非法真实图谱模式')
    if a_demo_policy or a_window_first:
        raise ValueError('正式模式禁止未会签的标签级演示假设')
    load_dotenv(ROOT/'.env')
    order=a_order_tool(orders or A_SEED/'orders.csv',products or A_SEED/'products.csv',as_of or os.getenv('ORDER_AS_OF'))
    reader=None
    if rule_reader:
        module,name=rule_reader.split(':',1)
        reader=getattr(import_module(module),name)
        if not callable(reader): raise TypeError('规则详情接口必须可调用')
    if (mode=='real-cache') != (vision_cache is not None):
        raise ValueError('real-cache 模式必须且仅能显式传 B 缓存')
    if mode == 'real-cache':
        vision = CachedRecognizer(vision_cache)
    else:
        vision = configured_recognizer(recognizer)
    driver=GraphDatabase.driver(os.environ['NEO4J_URI'],auth=(os.environ['NEO4J_USER'],os.environ['NEO4J_PASSWORD']),connection_timeout=10)
    try:
        driver.verify_connectivity()
        if window_aware:
            from .a_native import NativeWeek2GraphTool, QUERY_DIR
            if queries_dir is not None and Path(queries_dir).resolve()!=QUERY_DIR.resolve():
                raise ValueError('W2 真实检索固定使用 A 原始 graph/week2/queries；不允许旧模板混用')
            graph=NativeWeek2GraphTool(driver,os.getenv('NEO4J_DATABASE','neo4j'),reader)
        else:
            graph=Neo4jGraphTool(driver,queries_dir or ROOT/'graph/queries',os.getenv('NEO4J_DATABASE','neo4j'),reader)
        return ToolSet(vision, order, graph, mode, order.resolve_product, a_demo_policy,
                       window_aware=window_aware,a_window_first=a_window_first), driver
    except Exception:
        driver.close()
        raise


def public_node(state, fn, tools=None, *, kind):
    """Single-node API, real adapters by default, injection for tests.
    Routing with explicit product ID needs no external dependency. For full
    graph invocation E uses open_runtime, which shares the driver.
    """
    from common.error_codes import E02, E03, E04
    from dotenv import load_dotenv
    driver=None
    try:
        if tools is not None:
            return {**state, **fn(state,tools)}
        load_dotenv(ROOT/'.env')
        if kind=='image':
            # Tools used by this node only. Unused callables never run.
            active=ToolSet(configured_recognizer(),None,None,'real')
        elif kind in ('order','intent'):
            # An explicit product or unrelated text can route even without CSV config.
            if kind=='intent' and not os.getenv('ORDER_AS_OF'):
                return {**state, **fn(state,None)}
            order=a_order_tool(W2_SEED/'orders.csv',W2_SEED/'products.csv',os.getenv('ORDER_AS_OF'))
            active=ToolSet(None,order,None,'real',order.resolve_product)
        else:
            active,driver=real_tools(orders=W2_SEED/'orders.csv',products=W2_SEED/'products.csv',window_aware=True)
        return {**state, **fn(state,active)}
    except Exception:
        code=state.get('error') or {'image':E04,'order':E03}.get(kind,E02)
        delta={'error':code}
        if kind=='image': delta['image_result']=None
        if kind=='order': delta['order_info']=None
        if kind=='intent': delta['intent']='其他'
        if kind=='graph': delta.update(path_nodes=[],path_rels=[],rule_ids=[],hops=0,category_id=None,rule_evidence=None)
        if kind=='decide': delta.update(decision='需人工',reason='规则证据或依赖不可用')
        return {**state,**delta}
    finally:
        if driver is not None: driver.close()
