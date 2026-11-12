from enum import Enum
from typing import Optional


class NodeType(Enum):
    Rule = 1


def node_type_from_name(node_type_name: str) -> Optional[NodeType]:
    node_type_name_lower = node_type_name.lower()
    if node_type_name_lower == NodeType.Rule.name.lower():
        return NodeType.Rule
    else:
        return None
