"""C-2: v1.1 16-field business State; no trace or run metadata in State."""
from typing import Literal
from typing_extensions import TypedDict, Required
from pydantic import BaseModel, ConfigDict, Field

Decision = Literal['可退换', '不可退换', '需人工']
ErrorCode = Literal['E01', 'E02', 'E03', 'E04']
DamageType = Literal['裂痕', '污渍', '缺件', '包装破损', '无明显破损']
DAMAGE_PRIORITY = ('缺件', '包装破损', '裂痕', '污渍', '无明显破损')
Intent = Literal['售后退换', '售后咨询', '其他']
NODE_ORDER = ('image_understand','intent_route','graph_retrieve','order_query','decide')

class TaskInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    task_id: str = Field(min_length=1)
    query: str  # preserve original text; route handles blank query
    image_path: str | None = None

class RuleEvidence(TypedDict):
    standard_id: str
    damage_type: DamageType
    is_non_human: bool
    threshold: str

class AgentState(TypedDict, total=False):
    task_id: Required[str]
    query: Required[str]
    image_path: str | None
    image_result: dict | None
    intent: Required[Intent]
    category_id: str | None
    product_id: str | None
    path_nodes: list[str]
    path_rels: list[str]
    hops: Literal[0, 3, 4]
    rule_ids: list[str]
    rule_evidence: RuleEvidence | None
    order_info: dict | None
    decision: Decision | None
    reason: str | None
    error: ErrorCode | None

STATE_FIELDS = frozenset(AgentState.__annotations__)

def initial_state(task_id: str, query: str, image_path: str | None = None) -> dict:
    """Intent is required after routing, not invented at request entry."""
    task = TaskInput(task_id=task_id, query=query, image_path=image_path)
    return {**task.model_dump(), 'image_result': None, 'category_id': None,
            'product_id': None, 'path_nodes': [], 'path_rels': [], 'hops': 0,
            'rule_ids': [], 'rule_evidence': None, 'order_info': None, 'decision': None, 'reason': None, 'error': None}
