"""v1.1 §8.1: projection from A Standard properties, never infer business facts."""
from ..state import DAMAGE_PRIORITY

EVIDENCE_FIELDS = {"standard_id", "damage_type", "is_non_human", "threshold"}

def valid_evidence(value):
    return (isinstance(value, dict) and set(value) == EVIDENCE_FIELDS
            and isinstance(value["standard_id"], str) and bool(value["standard_id"].strip())
            and isinstance(value["damage_type"], str) and value["damage_type"] in DAMAGE_PRIORITY
            and type(value["is_non_human"]) is bool
            and isinstance(value["threshold"], str) and bool(value["threshold"].strip()))

def project_evidence(detail, damage_type):
    from .graph_tool import properties
    if not isinstance(detail, dict): return None
    standards = [p for n in detail.get("path_nodes", [])
                 if isinstance(p := properties(n, "Standard"), dict)
                 and (damage_type is None or p.get("damage_type") == damage_type)]
    standards.sort(key=lambda p: (p.get("rule_id", ""), p.get("damage_type", ""), p.get("standard_id", "")))
    for standard in standards[:1]:
        result = {k: standard.get(k) for k in EVIDENCE_FIELDS}
        if valid_evidence(result): return result
    return None
