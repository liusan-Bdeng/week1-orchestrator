"""Tool dependency injection; adapters are replaceable without changing nodes."""
from dataclasses import dataclass
from typing import Callable

@dataclass(frozen=True)
class ToolSet:
    recognize: Callable
    lookup_order: Callable
    retrieve_policy: Callable
    mode: str = 'mock'
    resolve_product: Callable | None = None
    a_demo_policy: bool = False

@dataclass(frozen=True)
class Retrieval:
    path: dict
    meta: dict
