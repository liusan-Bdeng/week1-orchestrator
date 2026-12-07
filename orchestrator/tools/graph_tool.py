"""A's four fields stay unchanged; candidate filtering occurs before decide."""
import json
from pathlib import Path
from copy import deepcopy
from .contracts import Retrieval
from ..errors import ToolFailure
from .evidence import project_evidence, valid_evidence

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


# A-1 Schema / A-3 query_notes: the fourth edge branches from Rule, not Window.
A_RELS = ['BelongsTo','AppliesTo','HasWindow','HasStandard']


def validate_a_path(row, product_id):
    from ..nodes.graph_retrieve import validate_path
    if not validate_path(row):
        return False
    if row['hops']==0:
        return True
    nodes=row['path_nodes']; hops=row['hops']
    standard_only=hops==3 and nodes[-1].startswith('Standard:')
    prefixes=['Product:','Category:','Rule:','Standard:'] if standard_only else ['Product:','Category:','Rule:','Window:','Standard:'][:hops+1]
    return (nodes[0]==f'Product:{product_id}' and len(row['rule_ids'])==1
            and nodes[2]==f"Rule:{row['rule_ids'][0]}"
            and all(n.startswith(p) and len(n)>len(p) for n,p in zip(nodes,prefixes))
            and row['path_rels']==(A_RELS[:2]+['HasStandard'] if standard_only else A_RELS[:hops]))


def select_a_path(batches, product_id):
    """Use original q3 row; q1/q2 cross-check. Never merge unrelated rows."""
    for rows in batches.values():
        if any(not validate_a_path(row,product_id) or row['hops']==0 for row in rows):
            raise ToolFailure('A-3 返回不合法路径')
    q1,q2,q3=(batches[i] for i in (1,2,3))
    def core(row): return {k: row[k] for k in KEYS}
    def window(row):
        return {**core(row),'path_nodes':row['path_nodes'][:4],'path_rels':row['path_rels'][:3],'hops':3}
    # W1 templates: q1 window, q2 window+standard, q3 optional standard.
    # For v1.1 native templates allow a 3-hop Standard path, cross-check legacy layout only.
    legacy=all(r['path_nodes'][3].startswith('Window:') for rs in batches.values() for r in rs)
    if legacy:
        if any(r['hops']!=3 for r in q1) or any(r['hops']!=4 for r in q2):
            raise ToolFailure('A-3 查询跳数不一致')
        c1,c2,c3=([core(r) for r in rs] for rs in (q1,q2,q3))
        if any(window(r) not in c1 for r in q3) or any(r not in c3 for r in c2) or any(r['hops']==4 and core(r) not in c2 for r in q3):
            raise ToolFailure('A-3 三模板结果不一致')
        if any(not any(window(r)==w for r in q3) for w in c1):
            raise ToolFailure('q3 未保留 q1 的窗口路径')
    def key(row):
        ev=row.get('rule_evidence')
        # Native v1.1 standard ordering; old IDs encode damage type.
        old_labels={'crack':'裂痕','missing':'缺件','package':'包装破损','pkg':'包装破损','stain':'污渍','none':'无明显破损'}
        label=ev['damage_type'] if valid_evidence(ev) else old_labels.get(row['path_nodes'][-1].rsplit('_',1)[-1],'')
        return (tuple(row['rule_ids']), not (valid_evidence(ev) or row['path_nodes'][-1].startswith('Standard:')),label,tuple(row['path_nodes']),json.dumps(row,ensure_ascii=False,sort_keys=True))
    return deepcopy(min(q3,key=key)) if q3 else deepcopy(EMPTY)



class Neo4jGraphTool:
    """A's unchanged three Cypher files plus read-only exact-path detail query."""
    def __init__(self, driver, queries_dir, database=None, rule_reader=None, *, window_aware=False):
        self.driver=driver
        self.database=database
        self.rule_reader=rule_reader
        self.templates=[(f'q_rule_{i}.cypher',(Path(queries_dir)/f'q_rule_{i}.cypher').read_text(encoding='utf-8')) for i in (1,2,3)]
        self.window_query = (Path(queries_dir) / 'q_window.cypher').read_text(encoding='utf-8') if window_aware else None
        self.evidence_query = (Path(queries_dir) / 'q_evidence.cypher').read_text(encoding='utf-8') if window_aware else None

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

    def __call__(self, *, product_id, damage_type=None, signed_days=None):
        from neo4j import unit_of_work

        # Cross-check all three templates in one read transaction.
        @unit_of_work(timeout=30)
        def fetch(tx):
            batches, executed = {}, []
            def read(name, cypher, params):
                rows = [record.data() for record in tx.run(cypher, parameters=params)]
                executed.append({'template': name, 'params': params, 'rows': rows})
                return rows

            for index, (name, cypher) in enumerate(self.templates, 1):
                params = {'product_id': product_id}
                if index in (2, 3):
                    params['damage_type'] = damage_type
                batches[index] = read(name, cypher, params)
            path = select_a_path(batches, product_id)
            if self.window_query and signed_days is not None and path['hops'] == 4:
                windows = read('q_window.cypher', self.window_query, {'rule_id': path['rule_ids'][0]})
                if (len(windows) != 1 or f"Window:{windows[0]['window_id']}" != path['path_nodes'][3]
                        or type(windows[0]['days']) is not int):
                    raise ToolFailure('规则窗口与检索路径不一致')
                if signed_days > windows[0]['days']:
                    path = next((row for row in batches[1] if row['path_nodes'] == path['path_nodes'][:4]), None)
                    if path is None:
                        raise ToolFailure('规则缺少对应的 3 跳窗口路径')
            if self.evidence_query and path['hops']:
                evidence=None
                if damage_type and any(n.startswith('Standard:') for n in path['path_nodes']):
                    rows=read('q_evidence.cypher', self.evidence_query, {'rule_id':path['rule_ids'][0],'damage_type':damage_type})
                    if len(rows)==1 and valid_evidence(rows[0]) and rows[0]['damage_type']==damage_type and f"Standard:{rows[0]['standard_id']}" in path['path_nodes']:
                        evidence=rows[0]
                path={**path,'rule_evidence':evidence}
            return path, executed

        with self.driver.session(database=self.database) as session:
            path, executed = session.execute_read(fetch)
        # Older A-3 four-field queries: read Standard from the same A graph only.
        # If new A explicitly supplies null, preserve null; do not fill it.
        if path['hops'] and 'rule_evidence' not in path:
            core={k:path[k] for k in KEYS}
            evidence=project_evidence(self.lookup_rule_details(product_id=product_id,path=core),damage_type) if any(n.startswith('Standard:') for n in core['path_nodes']) else None
            path={**path,'rule_evidence':evidence}
        return Retrieval(path,{'params':{'product_id':product_id,'damage_type':damage_type,'signed_days':signed_days},'executed':executed,
                               'source':'neo4j-a3','filter':'Standard.damage_type'})
