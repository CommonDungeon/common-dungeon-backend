"""The backend's tests. Run them from the repo root: venv/bin/python -m unittest

They use a scratch SQLite database, and never reach Firebase, Discord or the app's own database.
"""
from config.environment import Environment, EnvironmentConfig
from tools import scratch

# CURRENT_ENV is PROD for a moment during a prod deploy, and prod's rate limiter connects to Redis.
EnvironmentConfig.CURRENT_ENV = Environment.DEV
scratch.use_scratch_database()  # before the tests import the app, which connects to its database

from sqlalchemy import delete  # noqa: E402

from db.database import session_scope  # noqa: E402
from db.tables import Item  # noqa: E402
from source import itemtablesource  # noqa: E402


def catalog_item(name: str, **fields) -> dict:
    """An item of the catalog JSON that the random shop may draw, unless fields says otherwise."""
    return {
        'name': name,
        'description': 'A description.',
        'price': 'undetermined',
        'rarity': 'rare',
        'rarity_level': 'major',
        'attunement': False,
        'consumable': False,
        'official': True,
        'banned': False,
        'always_available': False,
        **fields,
    }


def fill_item_table(items: list[dict]):
    """Make these catalog items the only rows of the item table."""
    with session_scope() as session:
        session.execute(delete(Item))
    result = itemtablesource.import_catalog(items, dry_run=False)
    if result['refused']:
        raise AssertionError(f"The item table refused {result['refused']}")
