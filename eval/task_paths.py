"""Resolve dataset-owned paths and compare either supported gold path format."""
from pathlib import Path


def image_file(directory, value):
    base = Path(directory).resolve()
    path = Path(value.replace('\\', '/'))
    if path.is_absolute():
        return path
    if path.parts and path.parts[0] == base.name:
        return base.parent / path
    return base / path


def path_matches(gold, nodes, rels):
    if isinstance(gold, list):
        return gold == nodes
    if not isinstance(gold, str) or not nodes or len(nodes) != len(rels) + 1:
        return False
    actual = nodes[0] + ''.join(f' -[{rel}]-> {node}' for rel, node in zip(rels, nodes[1:]))
    return actual == gold.strip()
