"""A's natural-language standards are not numeric severity thresholds.
Default is conservative. Explicit demo policy is a provisional label-level assumption.
"""
from common.error_codes import E02
from ..tools.graph_tool import properties, validate_a_path
from ..tools.evidence import valid_evidence, project_evidence


def decide_a_evidence(path,detail,signed_days,damage_type,evidence=None,*,demo_policy=False,week2=False,window_first=False):
    rid=path['rule_ids'][0]
    def fail(reason):
        return {'decision':'需人工','reason':reason,'error':E02}
    def manual(reason):
        return {'decision':'需人工','reason':reason}
    if detail.get('path')!=path or not validate_a_path(path,path['path_nodes'][0].split(':',1)[1]):
        return fail('规则详情与实际路径不一致')
    nodes=detail.get('path_nodes')
    if not isinstance(nodes,list): return fail('规则详情缺失')
    def one(label):
        found=[p for n in nodes if isinstance(p:=properties(n,label),dict)]
        return found[0] if len(found)==1 else None
    r,w=one('Rule'),one('Window')
    if not r or not w or r.get('rule_id')!=rid or w.get('rule_id')!=rid or r.get('category_id')!=path['path_nodes'][1].split(':',1)[1] or (path['path_nodes'][3].startswith('Window:') and w.get('window_id')!=path['path_nodes'][3].split(':',1)[1]):
        return fail('规则或窗口与路径不一致')
    days=w.get('days'); decision=r.get('decision')
    if type(days) is not int or days<0 or w.get('start_from')!='签收' or decision not in ('可退换','不可退换','需人工'):
        return fail(f'规则 {rid} 的窗口或结论属性无效')
    prefix=f'规则 {rid}，签收 {signed_days} 天，窗口 {days} 天；'
    if signed_days > days:
        return manual(prefix+'已超出窗口；v1.1 空证据优先，等待窗口优先级会签。')
    if not valid_evidence(evidence) or evidence['damage_type']!=damage_type:
        return manual(prefix+f'未取得与{damage_type}对应的 rule_evidence，需人工复核。')
    s=one('Standard')
    if s is None or s.get('rule_id')!=rid or project_evidence(detail,damage_type)!=evidence:
        return fail(prefix+'标准属性与检索证据不一致')
    prefix+=f'视觉标签：{damage_type}；标准 {evidence["standard_id"]}；标准描述：{evidence["threshold"]}；'
    if decision=='需人工':
        return {'decision':decision,'reason':prefix+'图谱规则明确要求人工。'}
    return manual(prefix+'现有视觉契约无法证实文字阈值与实际成因，需人工复核。')
