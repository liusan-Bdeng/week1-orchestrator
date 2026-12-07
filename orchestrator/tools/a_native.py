"""C adapter for the *submitted* A W2 implementation, not a re-created query layer.

A returns seven keys; C forwards six path/evidence keys and handles error via
its frozen node contract. RecordingSession delegates every query to the actual Neo4j transaction.
"""
from copy import deepcopy
from pathlib import Path
from graph.week2 import retrieval as a
from common.error_codes import E02
from .contracts import Retrieval
from .graph_tool import validate_a_path
from .evidence import valid_evidence
from ..errors import ToolFailure

QUERY_DIR = Path(a.QUERY_DIR)
QUERIES = {p.read_text(encoding='utf-8'): p.name for p in QUERY_DIR.glob('*.cypher')}
FIELDS = {'path_nodes', 'path_rels', 'hops', 'rule_ids', 'category_id', 'rule_evidence', 'error'}

class RecordingSession:
    def __init__(self, delegate):
        self.delegate = delegate
        self.executed = []
        self.failed = False

    def run(self, query, **params):
        name = QUERIES.get(query)
        if name is None:
            self.failed = True
            raise ToolFailure('A 查询不在已提交模板中', E02)
        item = {'template': name, 'params': deepcopy(params)}
        self.executed.append(item)
        try:
            records = list(self.delegate.run(query, **params))
            item['rows'] = [r.data() for r in records]
            return records
        except Exception as exc:
            self.failed = True
            item['exception_type'] = type(exc).__name__
            raise


def native_retrieve(session, *, product_id, damage_type=None, signed_days=None, source):
    recorder = RecordingSession(session)
    result = a.retrieve(product_id=product_id, damage_types=[damage_type] if damage_type else [],
                        signed_days=signed_days, session=recorder)
    if not isinstance(result, dict) or set(result) != FIELDS:
        raise ToolFailure('A retrieve() 七键返回不符合契约', E02)
    error = result['error']
    row = {k: deepcopy(v) for k, v in result.items() if k != 'error'}
    if error not in (None, E02) or not validate_a_path(row, product_id):
        raise ToolFailure('A 检索返回的错误码或路径不合法', E02)
    if row['hops'] == 0:
        # A catches query exceptions and maps them to E02. Do not score those
        # as a genuine no-rule case; genuine E02 requires an empty q_rule_1.
        genuine_empty = bool(recorder.executed and recorder.executed[0].get('template') == 'q_rule_1.cypher'
                             and recorder.executed[0].get('rows') == [])
        if error != E02 or row['category_id'] is not None or row['rule_evidence'] is not None or recorder.failed or not genuine_empty:
            raise ToolFailure('A 查询失败/无效结果，不是可评分的无规则 E02', E02)
    else:
        if error is not None or recorder.failed or row['category_id'] != row['path_nodes'][1].split(':',1)[1]:
            raise ToolFailure('A 返回路径和错误状态冲突', E02)
        if row['hops'] == 3 and row['rule_evidence'] is not None:
            raise ToolFailure('A 3跳窗口路径不应包含 Standard 证据', E02)
        ev = row['rule_evidence']
        if ev is not None and (not valid_evidence(ev) or ev['damage_type'] != damage_type or row['path_nodes'][-1] != 'Standard:' + ev['standard_id']):
            raise ToolFailure('A 标准证据与路径不一致', E02)
    return Retrieval(row, {'source': source, 'adapter':'graph.week2.retrieval.retrieve',
                           'params': {'product_id':product_id,'damage_type':damage_type,'signed_days':signed_days},
                           'executed':recorder.executed,'a_error':error,
                           'query_failed':False})


class NativeWeek2GraphTool:
    def __init__(self, driver, database='neo4j', rule_reader=None):
        self.driver, self.database, self.rule_reader = driver, database, rule_reader

    def __call__(self, *, product_id, damage_type=None, signed_days=None):
        from neo4j import unit_of_work
        @unit_of_work(timeout=30)
        def fetch(tx):
            return native_retrieve(tx,product_id=product_id,damage_type=damage_type,signed_days=signed_days,source='neo4j-a3')
        with self.driver.session(database=self.database) as session:
            return session.execute_read(fetch)

    def lookup_rule_details(self, *, product_id, path):
        from .a_rule_reader import read_rule_details
        reader = self.rule_reader or read_rule_details
        detail = reader(driver=self.driver,database=self.database,product_id=product_id,path=deepcopy(path))
        if not isinstance(detail,dict) or detail.get('path') != path:
            raise ToolFailure('规则详情未绑定到实际检索路径', E02)
        return detail
