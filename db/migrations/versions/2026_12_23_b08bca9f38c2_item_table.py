"""item table

The magic item catalog, which lived in Firebase all_items2, and the items only players own.
tools/import_items.py fills it.

Revision ID: b08bca9f38c2
Revises: ae9ab685406f
Create Date: 2026-12-23 14:40:47.782658

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b08bca9f38c2'
down_revision: Union[str, Sequence[str], None] = 'ae9ab685406f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Constraints in tables.py's order, so the CREATE TABLE text matches create_all's.
    op.create_table(
        'item',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(collation='NOCASE'), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('price', sa.Text(), nullable=False),
        sa.Column('rarity', sa.String(), nullable=False),
        sa.Column('rarity_level', sa.String(), nullable=True),
        sa.Column('attunement', sa.Boolean(), nullable=False),
        sa.Column('consumable', sa.Boolean(), nullable=False),
        sa.Column('official', sa.Boolean(), nullable=False),
        sa.Column('banned', sa.Boolean(), nullable=False),
        sa.Column('always_available', sa.Boolean(), nullable=False),
        sa.Column('variants', sa.JSON(none_as_null=True), nullable=True),
        sa.Column('in_catalog', sa.Boolean(), nullable=False),
        sa.Column('origin', sa.String(), nullable=False),
        sa.Column('created_at', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_item')),
        sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_item_item_name_not_blank')),
        sa.CheckConstraint(
            'length(rarity) > 0 AND rarity = lower(trim(rarity))', name=op.f('ck_item_item_rarity_lowercase')
        ),
        sa.CheckConstraint(
            "rarity_level IN ('minor', 'major')", name=op.f('ck_item_item_rarity_level_minor_or_major')
        ),
        sa.CheckConstraint("json_type(variants) = 'array'", name=op.f('ck_item_item_variants_list')),
        sa.CheckConstraint("origin IN ('catalog', 'player_copy', 'dummy')", name=op.f('ck_item_item_origin_known')),
        sa.CheckConstraint(
            "banned = 1 OR (rarity IN ('common', 'uncommon', 'rare', 'very rare', 'legendary') "
            "AND rarity_level IS NOT NULL)",
            name=op.f('ck_item_item_priced_unless_banned'),
        ),
        sa.CheckConstraint(
            "banned = 1 OR rarity != 'common' OR always_available = 1",
            name=op.f('ck_item_item_common_always_available_unless_banned'),
        ),
        sqlite_autoincrement=True,
    )
    op.create_index('ix_item_name', 'item', ['name'], unique=True)


def downgrade() -> None:
    """Downgrade schema. This deletes every item: never on a database that matters."""
    op.drop_table('item')
