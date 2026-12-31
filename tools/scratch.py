"""Scratch stand-ins for the app's two databases, so that tools and tests can run the app's own code.

SQLite needs no imitation: scratch_database() gives the app a real database in a temporary folder.
FakeRef stands in for Firebase. It holds data, so that what the code writes can be read back, which a mock
wouldn't do.
"""

from __future__ import annotations

import atexit
import contextlib
import copy
import io
import json
import os
import tempfile
from typing import Optional

from config.environment import EnvironmentConfig


# ---------------------------------------------------------------- SQLite

def point_app_at(database_path):
    """Make the app use this database file from now on."""
    EnvironmentConfig.get_database_path = classmethod(lambda cls: database_path)
    from db import database
    # If it was imported before, its engine is still the one for the previous file.
    database.engine.dispose()
    database.engine = database._build_engine()
    database.SessionFactory.configure(bind=database.engine)
    return database


@contextlib.contextmanager
def scratch_database(contents: Optional[bytes] = None):
    """The app uses a scratch database inside the with block, and its own one again afterwards.

    It starts empty, or with these contents (database.backup_bytes()), migrated to the newest revision.
    """
    previous_path = EnvironmentConfig.get_database_path()
    with tempfile.TemporaryDirectory() as directory:
        scratch_path = os.path.join(directory, 'scratch.db')
        if contents is not None:
            with open(scratch_path, 'wb') as file:
                file.write(contents)
        database = point_app_at(scratch_path)
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # it announces the migration, as if a real database had one
                database.init_database()
            yield
        finally:
            point_app_at(previous_path)


def use_scratch_database():
    """Give the app an empty scratch database until the process ends."""
    until_exit = contextlib.ExitStack()
    until_exit.enter_context(scratch_database())
    atexit.register(until_exit.close)


# ---------------------------------------------------------------- Firebase

def firebase_normalize(value):
    """What Firebase keeps of a written value: nulls and empty objects or arrays disappear."""
    if isinstance(value, dict):
        kept = {k: firebase_normalize(v) for k, v in value.items()}
        kept = {k: v for k, v in kept.items() if v is not None}
        return kept or None
    if isinstance(value, list):
        kept = [firebase_normalize(v) for v in value]
        return kept if any(v is not None for v in kept) else None
    return value


class FakeRef:
    """In-memory stand-in for the firebase_admin.db.Reference calls the item, shop and player code makes."""

    def __init__(self, value=None):
        self.value = value

    def get(self):
        return copy.deepcopy(self.value)

    def set(self, value):
        self.value = firebase_normalize(json.loads(json.dumps(value)))

    def update(self, value):
        """A key may be a path, such as 'players/1/reserved_items', as in a Firebase multi-path update."""
        updated = self.get() or {}
        for path, new_value in value.items():
            *parents, key = path.split('/')
            parent_value = updated
            for parent in parents:
                parent_value = parent_value.setdefault(parent, {})
            parent_value[key] = new_value
        self.set(updated)

    def child(self, path):
        """For reading: what is written to the child doesn't reach this reference."""
        value = self.value
        for key in path.split('/'):
            value = (value or {}).get(key)
        return FakeRef(value)

    def order_by_key(self):
        return self

    def equal_to(self, key):
        return FakeRef({key: self.value[key]} if key in (self.value or {}) else {})
