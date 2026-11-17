"""Check the Alembic migrations in db/migrations against db/tables.py and against real databases.

Usage, from the repo root:

    venv/bin/python tools/check_migrations.py
        Builds one scratch database with create_all from db/tables.py and one with the
        migrations alone, through the same code the app runs at startup, and checks that
        both have the same schema, statement by statement. Run it after every new
        revision: a difference means the revision and tables.py disagree.

    venv/bin/python tools/check_migrations.py --upgrade-copy <database file>
        Copies the file with SQLite's backup API (it's only read, never written), runs
        the startup migration on the copy twice, and checks that nothing changed but the
        alembic_version table: the same schema, the same rows, the same AUTOINCREMENT
        counters. Use it on a snapshot of a deployed database before deploying a new
        revision to it.

Exits 0 if the check passes, 1 if it doesn't. Works in scratch files only.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from config.environment import EnvironmentConfig  # noqa: E402


def _point_app_at(database_path):
    """Make db.database build its engine on database_path. Call before importing it."""
    if 'db.database' in sys.modules:
        raise RuntimeError('db.database was imported before its path was set')
    EnvironmentConfig.get_database_path = classmethod(lambda cls: database_path)
    from db import database
    return database


def _schema(database, database_path):
    from sqlalchemy import create_engine
    engine = create_engine(f'sqlite:///{database_path}')
    try:
        with engine.connect() as connection:
            return database.schema_of(connection)
    finally:
        engine.dispose()


def _print_schema_difference(left_name, left, right_name, right):
    for entry in left:
        if entry not in right:
            print(f'  only in {left_name}: {entry}')
    for entry in right:
        if entry not in left:
            print(f'  only in {right_name}: {entry}')


def check_fresh_database():
    with tempfile.TemporaryDirectory() as scratch:
        migrated_path = os.path.join(scratch, 'migrated.db')
        created_path = os.path.join(scratch, 'create_all.db')
        database = _point_app_at(migrated_path)

        database.init_database()
        database.engine.dispose()

        from sqlalchemy import create_engine
        from db.tables import Base
        create_all_engine = create_engine(f'sqlite:///{created_path}')
        Base.metadata.create_all(create_all_engine)
        create_all_engine.dispose()

        migrated = _schema(database, migrated_path)
        created = _schema(database, created_path)
        print(f'{len(migrated)} tables and indexes from the migrations, {len(created)} from create_all.')
        if migrated != created:
            print('FAIL: the migrations and db/tables.py build different schemas:')
            _print_schema_difference('the migrations', migrated, 'create_all', created)
            return False
        print('OK: the migrations alone build the same schema as create_all.')
        return True


def _snapshot(source_path, target_path):
    source = sqlite3.connect(f'file:{source_path}?mode=ro', uri=True)
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _is_alembic_version_statement(line):
    return line.startswith(('CREATE TABLE alembic_version', 'INSERT INTO "alembic_version"'))


def _print_lines(label, lines, limit=20):
    for line in lines[:limit]:
        print(f'  {label}: {" ".join(line.split())[:200]}')
    if len(lines) > limit:
        print(f'  … and {len(lines) - limit} more')


def _state(database_path):
    """Everything in the file that a migration could change, without alembic_version."""
    connection = sqlite3.connect(f'file:{database_path}?mode=ro', uri=True)
    try:
        dump = [line for line in connection.iterdump() if not _is_alembic_version_statement(line)]
        tables = [row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' "
            "AND name != 'alembic_version' ORDER BY name"
        )]
        return {
            'dump': dump,
            'row counts': {table: connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in tables},
            'user_version': connection.execute('PRAGMA user_version').fetchone()[0],
            'integrity': connection.execute('PRAGMA integrity_check').fetchall(),
            'foreign keys': connection.execute('PRAGMA foreign_key_check').fetchall(),
        }
    finally:
        connection.close()


def _revision(database_path):
    connection = sqlite3.connect(f'file:{database_path}?mode=ro', uri=True)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alembic_version'"
        ).fetchone()
        if not exists:
            return None
        return [row[0] for row in connection.execute('SELECT version_num FROM alembic_version')]
    finally:
        connection.close()


def check_upgrade_of_copy(source_path):
    source_path = os.path.abspath(source_path)
    if not os.path.isfile(source_path):
        print(f'No such file: {source_path}')
        return False
    with tempfile.TemporaryDirectory() as scratch:
        copy_path = os.path.join(scratch, 'copy.db')
        _snapshot(source_path, copy_path)
        before = _state(copy_path)
        revision_before = _revision(copy_path)
        print(f'Copy of {source_path}: revision {revision_before}, rows {before["row counts"]}.')

        database = _point_app_at(copy_path)
        database.init_database()
        database.engine.dispose()
        after_first = _state(copy_path)
        revision_after = _revision(copy_path)
        print(f'After the startup migration: revision {revision_after}, rows {after_first["row counts"]}.')

        # A second start must find nothing to do.
        database.init_database()
        database.engine.dispose()
        after_second = _state(copy_path)
        revision_second = _revision(copy_path)

        passed = True
        for name, earlier, later in (('the first start', before, after_first),
                                     ('the second start', after_first, after_second)):
            for key in earlier:
                if earlier[key] != later[key]:
                    passed = False
                    print(f'FAIL: {name} changed {key}.')
                    if key == 'dump':
                        earlier_lines, later_lines = set(earlier['dump']), set(later['dump'])
                        _print_lines('before only', [line for line in earlier['dump'] if line not in later_lines])
                        _print_lines('after only', [line for line in later['dump'] if line not in earlier_lines])
                    else:
                        print(f'  before: {earlier[key]}')
                        print(f'  after: {later[key]}')
        if revision_second != revision_after:
            passed = False
            print(f'FAIL: the second start changed the revision from {revision_after} to {revision_second}.')
        if before['integrity'] != [('ok',)] or before['foreign keys']:
            print(f'Note: the copy was already unhealthy: {before["integrity"]}, {before["foreign keys"]}.')
        if passed:
            print('OK: the startup migration changed nothing but alembic_version, and a second start nothing at all.')
        return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--upgrade-copy', metavar='DATABASE', help='a database file to check an upgrade of')
    arguments = parser.parse_args()
    if arguments.upgrade_copy:
        passed = check_upgrade_of_copy(arguments.upgrade_copy)
    else:
        passed = check_fresh_database()
    sys.exit(0 if passed else 1)


if __name__ == '__main__':
    main()
