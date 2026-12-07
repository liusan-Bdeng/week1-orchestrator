"""Tool dependency injection; adapters are replaceable without changing nodes."""
from dataclasses import dataclass
from typing import Callable

@dataclass(frozen=True)
class ToolSet:
    recognize: Callable
    lookup_order: Callable
    retrieve_policy: Callable
    mode: str = 'explicit'
    resolve_product: Callable | None = None
    a_demo_policy: bool = False
    image_check: Callable | None = None
    request_order_id: str | None = None
    window_aware: bool = False
    a_window_first: bool = False  # explicit A/D diagnostic precedence; never part of State

@dataclass(frozen=True)
class Retrieval:
    path: dict
    meta: dict
