"""A's four fields stay unchanged; candidate filtering occurs before decide."""
import json
from pathlib import Path
from copy import deepcopy
from .contracts import Retrieval
from ..errors import ToolFailure

KEYS = {'path_nodes','path_rels','hops','rule_ids'}
EMPTY = {'path_nodes': [], 'path_rels': [], 'hops': 0, 'rule_ids': []}


def properties(node, label):
    # Proposed A/C convention; map A's real node shape here after sign-off.
    if not isinstance(node, dict):
        return None
    labels = node.get('labels', node.get('label', node.get('type', [])))
    if isinstance(labels, str):
        labels = [labels]
    if label not in labels:
        return None
    return node.get('properties', node)


class MockGraphTool:
    """符合 v1.0 路径契约的 Mock 图谱工具。"""

    def lookup_rule_details(self, *, product_id, path):
        """根据已命中的完整路径读取原始规则属性。"""

        matches = []

        for row in self.rows.get(product_id, []):

            nodes = row["path_nodes"]
            relations = row["path_rels"]

            if not relations:
                continue

            node_ids = [relations[0]["source"]] + [
                relation["target"]
                for relation in relations
            ]

            if len(nodes) != len(node_ids):
                continue

            # 转换成与检索节点一致的字符串路径
            candidate = {
                "path_nodes": [
                    f"{node['label']}:{node_id}"
                    for node, node_id in zip(nodes, node_ids)
                ],
                "path_rels": [
                    relation["type"]
                    for relation in relations
                ],
                "hops": row["hops"],
                "rule_ids": sorted(row["rule_ids"])
            }

            # 必须与之前实际命中的路径完全一致
            if candidate == path:
                matches.append(row)

        # 不存在或存在冲突时，不随意选择规则
        if len(matches) != 1:
            return None

        return deepcopy(matches[0])

    def __init__(self, path):
        self.rows = json.loads(
            Path(path).read_text(encoding="utf-8")
        )

    def __call__(self, *, product_id, damage_type=None):

        params = {
            "product_id": product_id,
            "damage_type": damage_type
        }

        rows = deepcopy(
            self.rows.get(product_id, [])
        )

        candidates = []

        # 根据真实传入的视觉标签筛选 Mock 路径
        for row in rows:
            standards = [
                properties(node, "Standard")
                for node in row["path_nodes"]
            ]

            standards = [
                item for item in standards
                if item is not None
            ]

            if damage_type is None or any(
                item.get("damage_type") == damage_type
                for item in standards
            ):
                candidates.append(row)

        # 无匹配规则
        if not candidates:
            return Retrieval(
                deepcopy(EMPTY),
                {
                    "params": params,
                    "source": "mock-v1"
                }
            )

        # 多条候选规则时不擅自选择
        if len(candidates) != 1:
            raise ToolFailure("存在多个候选路径，规则优先级待确认")

        row = candidates[0]

        nodes = row["path_nodes"]
        relations = row["path_rels"]

        # 根据原 Mock 关系记录取得实际节点编号
        node_ids = [relations[0]["source"]] + [
            relation["target"]
            for relation in relations
        ]

        if len(nodes) != len(node_ids):
            raise ToolFailure("Mock 路径节点与关系数量不一致")

        # 将旧 Mock 字典结构转换为新契约字符串结构
        path_nodes = [
            f"{node['label']}:{node_id}"
            for node, node_id in zip(nodes, node_ids)
        ]

        path_rels = [
            relation["type"]
            for relation in relations
        ]

        path = {
            "path_nodes": path_nodes,
            "path_rels": path_rels,
            "hops": row["hops"],
            "rule_ids": sorted(row["rule_ids"])
        }

        return Retrieval(
            path,
            {
                "params": params,
                "source": "mock-v1",
                "filter": "Standard.damage_type"
            }
        )



# A-1 Schema / A-3 query_notes: the fourth edge branches from Rule, not Window.
A_RELS = ['BelongsTo','AppliesTo','HasWindow','HasStandard']


def validate_a_path(row, product_id):
    from ..nodes.graph_retrieve import validate_path
    if not validate_path(row):
        return False
    if row['hops']==0:
        return True
    nodes=row['path_nodes']; hops=row['hops']
    prefixes=['Product:','Category:','Rule:','Window:','Standard:'][:hops+1]
    return (nodes[0]==f'Product:{product_id}' and len(row['rule_ids'])==1
            and nodes[2]==f"Rule:{row['rule_ids'][0]}"
            and all(n.startswith(p) and len(n)>len(p) for n,p in zip(nodes,prefixes))
            and row['path_rels']==A_RELS[:hops])


def select_a_path(batches, product_id):
    """Use original q3 row; q1/q2 cross-check. Never merge unrelated rows."""
    for rows in batches.values():
        if any(not validate_a_path(row,product_id) or row['hops']==0 for row in rows):
            raise ToolFailure('A-3 返回不合法路径')
    q1,q2,q3=(batches[i] for i in (1,2,3))
    if any(r['hops']!=3 for r in q1) or any(r['hops']!=4 for r in q2):
        raise ToolFailure('A-3 查询跳数不一致')
    def window(row):
        return {**row,'path_nodes':row['path_nodes'][:4],'path_rels':row['path_rels'][:3],'hops':3}
    if any(window(r) not in q1 for r in q3) or any(r not in q3 for r in q2) or any(r['hops']==4 and r not in q2 for r in q3):
        raise ToolFailure('A-3 三模板结果不一致')
    if any(not any(window(r)==w for r in q3) for w in q1):
        raise ToolFailure('q3 未保留 q1 的窗口路径')
    # Multiple distinct rules or standards are intentionally not collapsed into one path.
    unique={json.dumps(r,ensure_ascii=False,sort_keys=True):r for r in q3}
    if len(unique)>1:
        raise ToolFailure('多候选路径，优先级语义待会签')
    return deepcopy(next(iter(unique.values()))) if unique else deepcopy(EMPTY)


class Neo4jGraphTool:
    """A's unchanged three Cypher files plus read-only exact-path detail query."""
    def __init__(self, driver, queries_dir, database=None, rule_reader=None):
        self.driver=driver
        self.database=database
        self.rule_reader=rule_reader
        self.templates=[(f'q_rule_{i}.cypher',(Path(queries_dir)/f'q_rule_{i}.cypher').read_text(encoding='utf-8')) for i in (1,2,3)]

    def lookup_rule_details(self, *, product_id, path):
        if self.rule_reader is None:
            from .a_rule_reader import read_rule_details
            reader=read_rule_details
        else:
            reader=self.rule_reader
        detail=reader(driver=self.driver,database=self.database,product_id=product_id,path=deepcopy(path))
        if not isinstance(detail,dict) or detail.get('path')!=path:
            raise ToolFailure('规则详情未绑定到实际检索路径')
        return detail

    def __call__(self, *, product_id, damage_type=None):
        from neo4j import Query
        batches={}; executed=[]
        with self.driver.session(database=self.database) as session:
            # One read transaction keeps cross-checks together; fallback only for old fake drivers in tests.
            def fetch(tx):
                result={}; audit=[]
                for i,(name,cypher) in enumerate(self.templates,1):
                    params={'product_id':product_id}
                    if i in (2,3): params['damage_type']=damage_type
                    rows=[record.data() for record in tx.run(Query(cypher,timeout=30),parameters=params)]
                    result[i]=rows
                    audit.append({'template':name,'params':params,'rows':rows})
                return result,audit
            if hasattr(session,'execute_read'):
                batches,executed=session.execute_read(fetch)
            else:
                batches,executed=fetch(session)
        path=select_a_path(batches,product_id)
        return Retrieval(path,{'params':{'product_id':product_id,'damage_type':damage_type},'executed':executed,
                               'source':'neo4j-a3','filter':'Standard.damage_type'})
