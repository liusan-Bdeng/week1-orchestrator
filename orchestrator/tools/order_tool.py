"""Deterministic order facts from JSON; replace with MySQL in week 2."""
import json
from pathlib import Path
from copy import deepcopy

class JsonOrderTool:
    def __init__(self, path):
        self.orders = json.loads(Path(path).read_text(encoding='utf-8'))

    def __call__(self, order_id):
        return deepcopy(self.orders.get(order_id))
