from datetime import datetime, timezone
from sqlalchemy import func, select
from typing import Optional

from db.database import session_scope
from db.tables import Node, Rule
from model.nodetype import NodeType
from source.sourcefields import *


# Hard ceiling on how deep the tree may go. Every walk raises on exceeding it rather
# than spinning, so a malformed tree surfaces as an error instead of a hung greenlet.
MAX_TREE_DEPTH = 64


def _now_millis() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def _node_type_name(node_type) -> str:
    return node_type.name if isinstance(node_type, NodeType) else str(node_type)


def _parent_matches(parent_id):
    return Node.parent_id.is_(None) if parent_id is None else Node.parent_id == int(parent_id)


def _node_to_dict(node: Node, body: Optional[str] = None) -> dict:
    node_data = {
        NODE_FIELD_ID: node.id,
        NODE_FIELD_PARENT_ID: node.parent_id,
        NODE_FIELD_TYPE: node.node_type,
        NODE_FIELD_NAME: node.name,
        NODE_FIELD_SORT_ORDER: node.sort_order,
        NODE_FIELD_CREATED_AT: node.created_at,
        NODE_FIELD_UPDATED_AT: node.updated_at,
        NODE_FIELD_CREATED_BY: node.created_by_player_id,
        NODE_FIELD_LAST_MODIFIED_BY: node.last_modified_by_player_id,
    }
    if body is not None:
        node_data[RULE_FIELD_BODY] = body
    return node_data


def _select_nodes_with_body():
    return select(Node, Rule.body).outerjoin(Rule, Rule.node_id == Node.id)


def _rows_to_dicts(rows) -> list[dict]:
    return [_node_to_dict(node, "" if body is None else body) for node, body in rows]


# ---------------------------------------------------------------------------- reads


def get_node(node_id) -> Optional[dict]:
    with session_scope() as session:
        row = session.execute(_select_nodes_with_body().where(Node.id == int(node_id))).first()
        if row is None:
            return None
        return _rows_to_dicts([row])[0]


def get_nodes(node_ids) -> list[dict]:
    """Bulk fetch. Prefer this over calling get_node in a loop: every round trip is a
    blocking C call that the gevent hub cannot yield out of."""
    wanted_ids = [int(node_id) for node_id in node_ids]
    if not wanted_ids:
        return []
    with session_scope() as session:
        rows = session.execute(_select_nodes_with_body().where(Node.id.in_(wanted_ids))).all()
        nodes_by_id = {node_data[NODE_FIELD_ID]: node_data for node_data in _rows_to_dicts(rows)}
    return [nodes_by_id[node_id] for node_id in wanted_ids if node_id in nodes_by_id]


def get_children(parent_id) -> list[dict]:
    with session_scope() as session:
        rows = session.execute(
            _select_nodes_with_body()
            .where(_parent_matches(parent_id))
            .order_by(Node.sort_order, Node.id)
        ).all()
        return _rows_to_dicts(rows)


def get_all_nodes_of_type(node_type) -> list[dict]:
    with session_scope() as session:
        rows = session.execute(
            _select_nodes_with_body()
            .where(Node.node_type == _node_type_name(node_type))
            .order_by(Node.name, Node.id)
        ).all()
        return _rows_to_dicts(rows)


def get_tree_outline(root_id=None) -> list[dict]:
    """The tree without any payload: enough to render a navigation sidebar without
    shipping every rule body to the client."""
    return _build_tree(include_body=False, root_id=root_id)


def get_tree(root_id=None) -> list[dict]:
    """The whole tree including every rule body."""
    return _build_tree(include_body=True, root_id=root_id)


def get_ancestors(node_id) -> list[dict]:
    """The chain from the root down to and including node_id, in that order, for
    breadcrumbs. Empty if the node does not exist."""
    with session_scope() as session:
        nodes = session.execute(select(Node)).scalars().all()
        nodes_by_id = {node.id: _node_to_dict(node) for node in nodes}

    target = nodes_by_id.get(int(node_id))
    if target is None:
        return []

    chain = []
    current = target
    while current is not None:
        if len(chain) >= MAX_TREE_DEPTH:
            raise ValueError(
                f"Ancestor chain of node {node_id} exceeds {MAX_TREE_DEPTH}; the tree is malformed."
            )
        chain.append(current)
        parent_id = current[NODE_FIELD_PARENT_ID]
        current = nodes_by_id.get(parent_id) if parent_id is not None else None
    chain.reverse()
    return chain


def _build_tree(include_body: bool, root_id=None) -> list[dict]:
    # One query for the whole table, assembled in Python. At this size that is both
    # faster and simpler than a recursive CTE, and it is a single blocking call
    # instead of one per level.
    with session_scope() as session:
        if include_body:
            nodes_data = _rows_to_dicts(
                session.execute(_select_nodes_with_body().order_by(Node.sort_order, Node.id)).all()
            )
        else:
            nodes = session.execute(select(Node).order_by(Node.sort_order, Node.id)).scalars().all()
            nodes_data = [_node_to_dict(node) for node in nodes]

    nodes_by_id = {}
    for node_data in nodes_data:
        node_data[NODE_FIELD_CHILDREN] = []
        nodes_by_id[node_data[NODE_FIELD_ID]] = node_data

    roots = []
    for node_data in nodes_data:
        parent_id = node_data[NODE_FIELD_PARENT_ID]
        parent = nodes_by_id.get(parent_id) if parent_id is not None else None
        if parent is None:
            roots.append(node_data)
        else:
            parent[NODE_FIELD_CHILDREN].append(node_data)

    _assert_tree_is_sane(roots, len(nodes_data))

    if root_id is None:
        return roots
    subtree_root = nodes_by_id.get(int(root_id))
    return [subtree_root] if subtree_root is not None else []


def _assert_tree_is_sane(roots: list[dict], expected_count: int):
    """A parent cycle produces nodes reachable from no root at all, so they would
    silently vanish from the assembled tree. Count them instead of trusting it."""
    reachable = 0
    stack = [(root, 1) for root in roots]
    while stack:
        node_data, depth = stack.pop()
        if depth > MAX_TREE_DEPTH:
            raise ValueError(f"Tree is deeper than {MAX_TREE_DEPTH} levels; refusing to assemble it.")
        reachable += 1
        for child in node_data[NODE_FIELD_CHILDREN]:
            stack.append((child, depth + 1))
    if reachable != expected_count:
        raise ValueError(
            f"{expected_count - reachable} node(s) are unreachable from any root; "
            f"the tree contains a parent cycle."
        )


# --------------------------------------------------------------------------- writes


def add_node(node_type, name, parent_id=None, body=None, sort_order=None, created_by=None) -> dict:
    """Appends a node under parent_id, or at the root when it is None. A Rule node
    always gets its payload row, written in the same transaction."""
    type_name = _node_type_name(node_type)
    clean_name = str(name).strip()
    if not clean_name:
        raise ValueError("Node name cannot be blank.")

    clean_body = "" if body is None else str(body)
    now = _now_millis()

    with session_scope() as session:
        if parent_id is not None:
            parent_id = int(parent_id)
            if session.get(Node, parent_id) is None:
                raise ValueError(f"Parent node {parent_id} does not exist.")

        node = Node(
            parent_id=parent_id,
            node_type=type_name,
            name=clean_name,
            sort_order=_next_sort_order(session, parent_id) if sort_order is None else int(sort_order),
            created_at=now,
            updated_at=now,
            created_by_player_id=created_by,
            last_modified_by_player_id=created_by,
        )
        session.add(node)
        session.flush()  # assigns node.id

        if type_name == NodeType.Rule.name:
            session.add(Rule(node_id=node.id, body=clean_body))
            session.flush()
            return _node_to_dict(node, clean_body)
        return _node_to_dict(node)


def update_node(node_id, name, last_modified_by=None) -> Optional[dict]:
    """Renames a node. Deliberately does not touch the body: merging the two would make
    None mean both "leave alone" and "clear", which eventually blanks a rule on rename."""
    clean_name = str(name).strip()
    if not clean_name:
        raise ValueError("Node name cannot be blank.")

    with session_scope() as session:
        node = session.get(Node, int(node_id))
        if node is None:
            return None
        node.name = clean_name
        node.updated_at = _now_millis()
        if last_modified_by is not None:
            node.last_modified_by_player_id = last_modified_by
        session.flush()
        return _node_to_dict(node, node.rule.body if node.rule is not None else None)


def update_rule_body(node_id, body, last_modified_by=None) -> Optional[dict]:
    """Replaces a rule's prose. Also bumps the node's updated_at, so "last edited" is
    not silently stale after the most common kind of edit there is."""
    clean_body = "" if body is None else str(body)
    with session_scope() as session:
        node = session.get(Node, int(node_id))
        if node is None:
            return None
        if node.node_type != NodeType.Rule.name:
            raise ValueError(f"Node {node_id} is of type {node.node_type}, not {NodeType.Rule.name}.")

        rule = session.get(Rule, int(node_id))
        if rule is None:
            session.add(Rule(node_id=node.id, body=clean_body))
        else:
            rule.body = clean_body

        node.updated_at = _now_millis()
        if last_modified_by is not None:
            node.last_modified_by_player_id = last_modified_by
        session.flush()
        return _node_to_dict(node, clean_body)


def move_node(node_id, new_parent_id, new_sort_order=None, last_modified_by=None) -> Optional[dict]:
    """Reparents a node. new_parent_id is required and positional: passing None here
    means "make this a root", never "leave the parent alone"."""
    with session_scope() as session:
        node = session.get(Node, int(node_id))
        if node is None:
            return None

        target_parent_id = None if new_parent_id is None else int(new_parent_id)
        # Checked inside this transaction, not before it, so the ancestry cannot change
        # between the check and the write.
        _assert_no_cycle(session, int(node_id), target_parent_id)

        node.parent_id = target_parent_id
        # Excluded because this query autoflushes the new parent_id first, so the node
        # would count itself, at its old sort_order, among its new siblings.
        node.sort_order = (
            _next_sort_order(session, target_parent_id, excluded_node_id=node.id)
            if new_sort_order is None else int(new_sort_order)
        )
        node.updated_at = _now_millis()
        if last_modified_by is not None:
            node.last_modified_by_player_id = last_modified_by
        session.flush()
        return _node_to_dict(node, node.rule.body if node.rule is not None else None)


def reorder_children(parent_id, ordered_node_ids, last_modified_by=None):
    """Renumbers a parent's children to 0..n-1 in the given order.

    The id list must be exactly that parent's current children. Anything else is
    rejected whole rather than applied halfway, so a stale list from the client cannot
    leave half the document reordered.
    """
    requested_ids = [int(node_id) for node_id in ordered_node_ids]
    if len(set(requested_ids)) != len(requested_ids):
        raise ValueError("The requested order contains duplicate node ids.")

    now = _now_millis()
    with session_scope() as session:
        current_ids = set(
            session.execute(select(Node.id).where(_parent_matches(parent_id))).scalars().all()
        )
        if set(requested_ids) != current_ids:
            missing = sorted(current_ids - set(requested_ids))
            unexpected = sorted(set(requested_ids) - current_ids)
            raise ValueError(
                f"The supplied ids are not exactly the children of parent {parent_id}. "
                f"Missing: {missing}. Not children of this parent: {unexpected}."
            )

        for position, child_id in enumerate(requested_ids):
            child = session.get(Node, child_id)
            child.sort_order = position
            child.updated_at = now
            if last_modified_by is not None:
                child.last_modified_by_player_id = last_modified_by


def delete_node(node_id) -> list[dict]:
    """Deletes a node and everything under it. Returns what was removed, bodies
    included, with node_id first and every parent before its children, so the caller
    can prune its own view and log what went. There is no undo."""
    with session_scope() as session:
        node = session.get(Node, int(node_id))
        if node is None:
            return []
        deleted_ids = _collect_subtree_ids(session, int(node_id))
        # Read inside the delete's own transaction, so what is returned is exactly what
        # the cascade below removes.
        rows = session.execute(_select_nodes_with_body().where(Node.id.in_(deleted_ids))).all()
        nodes_by_id = {node_data[NODE_FIELD_ID]: node_data for node_data in _rows_to_dicts(rows)}
        # Only this row is deleted here; the database's ON DELETE CASCADE removes the
        # descendants and every rule row. That needs PRAGMA foreign_keys=ON, which
        # db.database sets on every connection.
        session.delete(node)
        return [nodes_by_id[deleted_id] for deleted_id in deleted_ids]


def validate_tree() -> dict:
    """Consistency check for the invariants SQLite cannot enforce declaratively.
    Everything but the totals should be zero or False."""
    with session_scope() as session:
        total_nodes = session.execute(select(func.count()).select_from(Node)).scalar()
        rule_nodes = session.execute(
            select(func.count()).select_from(Node).where(Node.node_type == NodeType.Rule.name)
        ).scalar()
        rule_rows = session.execute(select(func.count()).select_from(Rule)).scalar()
        rules_without_payload = session.execute(
            select(func.count())
            .select_from(Node)
            .outerjoin(Rule, Rule.node_id == Node.id)
            .where(Node.node_type == NodeType.Rule.name)
            .where(Rule.node_id.is_(None))
        ).scalar()
        orphaned_payloads = session.execute(
            select(func.count())
            .select_from(Rule)
            .outerjoin(Node, Node.id == Rule.node_id)
            .where(Node.id.is_(None))
        ).scalar()

    tree_has_cycle = False
    try:
        _build_tree(include_body=False)
    except ValueError:
        tree_has_cycle = True

    return {
        "total_nodes": total_nodes,
        "rule_nodes": rule_nodes,
        "rule_rows": rule_rows,
        "rules_without_payload": rules_without_payload,
        "orphaned_payloads": orphaned_payloads,
        "tree_has_cycle": tree_has_cycle,
    }


# ------------------------------------------------------------------------- internals


def _next_sort_order(session, parent_id, excluded_node_id=None) -> int:
    query = select(func.max(Node.sort_order)).where(_parent_matches(parent_id))
    if excluded_node_id is not None:
        query = query.where(Node.id != excluded_node_id)
    highest = session.execute(query).scalar()
    return 0 if highest is None else int(highest) + 1


def _assert_no_cycle(session, node_id: int, new_parent_id: Optional[int]):
    """A node may not be moved beneath itself or any of its own descendants.

    SQL cannot express this: a CHECK constraint sees one row, so it catches a node
    parented to itself and nothing else. A two-node cycle passes every constraint,
    produces a ring reachable from no root, and hangs any naive walk.
    """
    if new_parent_id is None:
        return
    if new_parent_id == node_id:
        raise ValueError("A node cannot be its own parent.")

    ancestor_id = new_parent_id
    steps = 0
    while ancestor_id is not None:
        steps += 1
        if steps > MAX_TREE_DEPTH:
            raise ValueError(f"Ancestor walk exceeded {MAX_TREE_DEPTH}; the tree is already malformed.")
        if ancestor_id == node_id:
            raise ValueError(f"Cannot move node {node_id} beneath its own descendant {new_parent_id}.")
        ancestor = session.get(Node, ancestor_id)
        if ancestor is None:
            raise ValueError(f"Parent node {new_parent_id} does not exist.")
        ancestor_id = ancestor.parent_id


def _collect_subtree_ids(session, root_id: int) -> list[int]:
    pairs = session.execute(select(Node.id, Node.parent_id)).all()
    children_by_parent = {}
    for child_id, parent_id in pairs:
        children_by_parent.setdefault(parent_id, []).append(child_id)

    collected = []
    stack = [(root_id, 1)]
    while stack:
        current_id, depth = stack.pop()
        if depth > MAX_TREE_DEPTH:
            raise ValueError(f"Subtree of node {root_id} is deeper than {MAX_TREE_DEPTH} levels.")
        collected.append(current_id)
        for child_id in children_by_parent.get(current_id, []):
            stack.append((child_id, depth + 1))
    return collected
