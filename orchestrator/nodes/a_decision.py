"""A's natural-language standards are not numeric severity thresholds.
Default is conservative. Explicit demo policy is a provisional label-level assumption.
"""
from common.error_codes import E02
from ..tools.graph_tool import properties, validate_a_path


def decide_a_evidence(path,detail,signed_days,damage_type,*,demo_policy=False):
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
    if not r or not w or r.get('rule_id')!=rid or w.get('rule_id')!=rid or r.get('category_id')!=path['path_nodes'][1].split(':',1)[1] or w.get('window_id')!=path['path_nodes'][3].split(':',1)[1]:
        return fail('规则或窗口与路径不一致')
    days=w.get('days'); decision=r.get('decision')
    if type(days) is not int or days<0 or w.get('start_from')!='签收' or decision not in ('可退换','不可退换','需人工'):
        return fail(f'规则 {rid} 的窗口或结论属性无效')
    prefix=f'规则 {rid}，签收 {signed_days} 天，窗口 {days} 天；'
    if path['hops']==3:
        return manual(prefix+f'未取得与{damage_type}对应的破损标准，需人工复核（保留3跳路径）。')
    s=one('Standard')
    if not s or s.get('rule_id')!=rid or s.get('standard_id')!=path['path_nodes'][4].split(':',1)[1] or s.get('damage_type')!=damage_type or type(s.get('is_non_human')) is not bool or not isinstance(s.get('threshold'),str) or not s['threshold'].strip():
        return fail(prefix+'标准属性缺失或与实际路径不一致')
    prefix+=f'视觉标签：{damage_type}；标准描述：{s["threshold"]}；图谱标准 is_non_human={str(s["is_non_human"]).lower()}；'
    if signed_days>days:
        return manual(prefix+'超出窗口，A 未定义超窗裁决，需人工。')
    if decision=='需人工':
        return manual(prefix+'图谱规则明确要求人工。')
    if not demo_policy:
        return manual(prefix+'当前视觉契约仅有标签和等级，无法证实文字阈值及实际成因；需人工复核。')
    if damage_type=='无明显破损' or (decision=='可退换' and not s['is_non_human']):
        return manual(prefix+'不满足演示自动判定条件，需人工。')
    return {'decision':decision,'reason':prefix+'【演示假设，待 A/D/F 会签】标签命中暂视作标准匹配，未验证文字阈值或实际成因；读取图谱规则结论：'+decision+'。'}
