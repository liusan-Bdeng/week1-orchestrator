"""Explicit mock, A CSV, A live graph, and complete A/B modes."""
import os
from pathlib import Path
from .contracts import ToolSet
from .graph_tool import MockGraphTool, Neo4jGraphTool
from .order_tool import JsonOrderTool
from .vision_tool import mock_recognize, load_recognizer
from .a_seed import ASeedGraphTool, ASeedOrderTool

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT/'orchestrator'/'fixtures'
A_SEED = ROOT/'graph'/'seed'


def mock_tools():
    return ToolSet(mock_recognize, JsonOrderTool(FIXTURES/'orders.json'),
                   MockGraphTool(FIXTURES/'paths.json'))


def a_order_tool(orders, products, as_of):
    if not as_of:
        raise ValueError('A 模式必须显式指定 --as-of YYYY-MM-DD')
    return ASeedOrderTool(orders, products, as_of)


def a_seed_tools(*, as_of, seed_dir=A_SEED, orders=None, a_demo_policy=False):
    seed_dir=Path(seed_dir)
    order=a_order_tool(orders or seed_dir/'orders.csv',seed_dir/'products.csv',as_of)
    return ToolSet(mock_recognize,order,ASeedGraphTool(seed_dir),'a-seed',order.resolve_product,a_demo_policy)


def real_tools(orders=None, queries_dir=None, recognizer='vision.damage_detector:recognize', rule_reader=None,
               *, as_of=None, products=None, mode='real', a_demo_policy=False):
    from dotenv import load_dotenv
    from importlib import import_module
    from neo4j import GraphDatabase
    if mode not in ('a-neo4j','real'):
        raise ValueError('非法真实图谱模式')
    order=a_order_tool(orders or A_SEED/'orders.csv',products or A_SEED/'products.csv',as_of)
    reader=None
    if rule_reader:
        module,name=rule_reader.split(':',1)
        reader=getattr(import_module(module),name)
        if not callable(reader): raise TypeError('规则详情接口必须可调用')
    vision=mock_recognize if mode=='a-neo4j' else load_recognizer(recognizer)
    load_dotenv(ROOT/'.env')
    driver=GraphDatabase.driver(os.environ['NEO4J_URI'],auth=(os.environ['NEO4J_USER'],os.environ['NEO4J_PASSWORD']),connection_timeout=10)
    try:
        driver.verify_connectivity()
        return ToolSet(vision,order,Neo4jGraphTool(driver,queries_dir or ROOT/'graph/queries',os.getenv('NEO4J_DATABASE','neo4j'),reader),mode,order.resolve_product,a_demo_policy),driver
    except Exception:
        driver.close()
        raise
