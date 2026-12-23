"""Scratch stand-ins for the app's two databases, so that tools and tests can run the app's own code.

SQLite needs no imitation: use_scratch_database() gives the app a real database in a temporary folder.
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
import shutil
import sys
import tempfile

from config.environment import EnvironmentConfig


# ---------------------------------------------------------------- SQLite

def point_app_at(database_path):
    """Make db.database build its engine on database_path. Call before importing it."""
    if 'db.database' in sys.modules:
        raise RuntimeError('db.database was imported before its path was set')
    EnvironmentConfig.get_database_path = classmethod(lambda cls: database_path)
    from db import database
    return database


def use_scratch_database():
    """Give the app an empty database, migrated to the newest revision and deleted when the process ends.
    Call before importing any app module that uses db.database."""
    directory = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    database = point_app_at(os.path.join(directory, 'scratch.db'))
    with contextlib.redirect_stdout(io.StringIO()):  # it announces the migration, as if a real database had one
        database.init_database()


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
        self.set({**(self.value or {}), **value})

    def order_by_key(self):
        return self

    def equal_to(self, key):
        return FakeRef({key: self.value[key]} if key in (self.value or {}) else {})
