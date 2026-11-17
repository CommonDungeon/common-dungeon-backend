"""baseline: node and rule

The schema create_all made from db/tables.py before Alembic. The databases that
existed then (dev, test, prod) are stamped with this revision at startup instead of
running it (database._stamp_if_made_by_create_all), so it only ever builds new ones.
It must keep producing exactly that schema: the stamp compares against it.

Revision ID: ae9ab685406f
Revises:
Create Date: 2026-11-17 14:54:47.946535

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ae9ab685406f'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Constraints in the order create_all emits them, so the CREATE TABLE text matches.
    op.create_table(
        'node',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('node_type', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.Integer(), nullable=False),
        sa.Column('created_by_player_id', sa.String(), nullable=True),
        sa.Column('last_modified_by_player_id', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_node')),
        sa.CheckConstraint('parent_id IS NULL OR parent_id != id', name=op.f('ck_node_node_not_own_parent')),
        sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_node_node_name_not_blank')),
        sa.ForeignKeyConstraint(['parent_id'], ['node.id'], name=op.f('fk_node_parent_id_node'), ondelete='CASCADE'),
        sqlite_autoincrement=True,
    )
    op.create_index('ix_node_parent_id_sort_order', 'node', ['parent_id', 'sort_order'], unique=False)
    op.create_index('ix_node_node_type_name', 'node', ['node_type', 'name'], unique=False)

    op.create_table(
        'rule',
        sa.Column('node_id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('node_id', name=op.f('pk_rule')),
        sa.ForeignKeyConstraint(['node_id'], ['node.id'], name=op.f('fk_rule_node_id_node'), ondelete='CASCADE'),
    )


def downgrade() -> None:
    """Downgrade schema. This deletes every rule: never on a database that matters."""
    op.drop_table('rule')
    op.drop_table('node')
