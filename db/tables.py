from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, MetaData, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from typing import Optional


# Every constraint and index must be named. SQLite cannot drop an unnamed constraint,
# and Alembic's batch_alter_table (which rebuilds the whole table on SQLite) needs a
# name to reference. Free to set now, a table rebuild to retrofit later.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Node(Base):
    """Structural metadata for one element of the Element Tree.

    The tree is an adjacency list: a node points at its parent, roots have no parent.
    Type-specific payload lives in a separate table keyed by this node's id (see Rule),
    which keeps this table narrow enough to load the whole tree skeleton cheaply.
    """

    __tablename__ = 'node'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey('node.id', ondelete='CASCADE'), nullable=True
    )
    node_type: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Epoch milliseconds, UTC. Written explicitly by treesource, never by onupdate=,
    # because a bulk UPDATE bypasses onupdate= silently.
    created_at: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[int] = mapped_column(Integer, nullable=False)
    # Discord player ids. Not foreign keys: players still live in Firebase. Named so
    # they can become real foreign keys after that migration without a rename.
    created_by_player_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_modified_by_player_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # passive_deletes is mandatory. Without it SQLAlchemy loads the payload row and
    # issues UPDATE rule SET node_id = NULL before deleting, which is not what we want
    # and fails loudly only by luck. With it, the database's ON DELETE CASCADE runs.
    rule: Mapped[Optional["Rule"]] = relationship(
        back_populates='node',
        cascade='all, delete-orphan',
        passive_deletes=True,
        uselist=False,
    )

    # No children relationship on purpose. Deleting a subtree is left entirely to the
    # database's ON DELETE CASCADE, so there is no ORM-side cascade to misconfigure.
    __table_args__ = (
        CheckConstraint('parent_id IS NULL OR parent_id != id', name='node_not_own_parent'),
        CheckConstraint('length(trim(name)) > 0', name='node_name_not_blank'),
        Index('ix_node_parent_id_sort_order', 'parent_id', 'sort_order'),
        Index('ix_node_node_type_name', 'node_type', 'name'),
        # Emits the AUTOINCREMENT keyword. Without it SQLite reuses the ids of deleted
        # rows, so a bookmarked link or a cross-reference in a rule body would silently
        # start pointing at a different node.
        {'sqlite_autoincrement': True},
    )


class Rule(Base):
    """Payload for a node of type NodeType.Rule.

    body is NOT NULL and defaults to empty: a heading with no prose of its own is an
    empty string, never a missing row. One representation of 'no text', not two.
    """

    __tablename__ = 'rule'

    node_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey('node.id', ondelete='CASCADE'),
        primary_key=True,
        autoincrement=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False, default='')

    node: Mapped["Node"] = relationship(back_populates='rule')
