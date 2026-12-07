"""C-owned supplementary read-only query against A's actual Neo4j schema.
Does not change A-3 templates, graph, or the 16-field State.
"""
from copy import deepcopy
from .graph_tool import validate_a_path
from ..errors import ToolFailure

BASE = '''MATCH (p:Product {product_id:$product_id})-[:BelongsTo]->(c:Category {category_id:$category_id})
-[:AppliesTo]->(r:Rule {rule_id:$rule_id})-[:HasWindow]->(w:Window {window_id:$window_id})
'''
STANDARD = 'MATCH (r)-[:HasStandard]->(s:Standard {standard_id:$standard_id})\n'


def read_rule_details(*,driver,database,product_id,path):
    if not validate_a_path(path,product_id) or path['hops']==0:
        raise ToolFailure('详情读取路径无效')
    from neo4j import Query
    ids=[n.split(':',1)[1] for n in path['path_nodes']]
    params=dict(zip(('product_id','category_id','rule_id','window_id','standard_id'),ids))
    standard_only=path['hops']==3 and path['path_nodes'][-1].startswith('Standard:')
    has_standard=path['hops']==4 or standard_only
    base=BASE
    if standard_only:
        params.pop('window_id',None); params['standard_id']=ids[3]
        base=BASE.replace(' {window_id:$window_id}', '')
    query=base+(STANDARD if has_standard else '')+'RETURN properties(r) AS rule, properties(w) AS window, '+('properties(s)' if has_standard else 'null')+' AS standard'
    with driver.session(database=database) as session:
        rows=[record.data() for record in session.run(Query(query,timeout=30),parameters=params)]
    if len(rows)!=1:
        raise ToolFailure('规则详情不存在或不唯一')
    row=rows[0]; r=row.get('rule'); w=row.get('window'); s=row.get('standard')
    if not isinstance(r,dict) or not isinstance(w,dict) or r.get('rule_id')!=ids[2] or (not standard_only and w.get('window_id')!=ids[3]) or w.get('rule_id')!=ids[2] or r.get('category_id')!=ids[1]:
        raise ToolFailure('图谱规则或窗口属性不一致')
    nodes=[{'label':'Rule','properties':r},{'label':'Window','properties':w}]
    if has_standard:
        if not isinstance(s,dict) or s.get('standard_id')!=params['standard_id'] or s.get('rule_id')!=ids[2]:
            raise ToolFailure('图谱破损标准属性不一致')
        nodes.append({'label':'Standard','properties':s})
    return {'path':deepcopy(path),'path_nodes':nodes,'evidence_source':'neo4j-a-schema'}
