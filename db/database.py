from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
import os
import re
import sqlite3
import tempfile

from config.environment import EnvironmentConfig


MIGRATIONS_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'migrations')

# The revision that creates the schema create_all made before Alembic: node and rule as
# db/tables.py had them from 2026-09-21. Databases made back then are stamped with it,
# never re-created (see _stamp_if_made_by_create_all).
BASELINE_REVISION = 'ae9ab685406f'

# Defence in depth. With a single pooled connection this process cannot contend with
# itself, so this should never fire; if it ever does, that is the alarm.
BUSY_TIMEOUT_MS = 5000
# How long a greenlet waits for the single connection before giving up. Must be finite:
# an unbounded wait turns a leaked session into a permanent hang.
POOL_TIMEOUT_SECONDS = 10


def _build_engine():
    # create_engine opens no connection, so building this at import time costs nothing
    # and means any module that imports us has a working session_scope without having
    # to remember an init call.
    built_engine = create_engine(
        f"sqlite:///{EnvironmentConfig.get_database_path()}",
        poolclass=QueuePool,
        # Exactly one connection, by design. sqlite3 is a blocking C extension that
        # gevent cannot yield out of, so two connections contending for a write lock
        # freeze the whole server inside SQLite's busy handler for the full timeout.
        # With one connection that contention cannot happen, and greenlets queueing for
        # it wait on a gevent-patched threading.Condition, which yields to the hub.
        pool_size=1,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT_SECONDS,
    )

    @event.listens_for(built_engine, "connect")
    def _set_connection_pragmas(dbapi_connection, _connection_record):
        # Stops the sqlite3 driver from issuing BEGIN itself; _begin_transaction below
        # does it instead. Outside a BEGIN every statement now autocommits, which is
        # what these PRAGMAs and init_database's journal_mode need.
        dbapi_connection.isolation_level = None
        # These do not persist in the file and must be set on every connection.
        # foreign_keys in particular defaults to OFF, which makes every ON DELETE
        # CASCADE in tables.py silently decorative.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.close()

    @event.listens_for(built_engine, "begin")
    def _begin_transaction(connection):
        # Left to itself the sqlite3 driver opens a transaction only at the first
        # INSERT, UPDATE or DELETE, so the SELECTs before it ran outside the transaction
        # they were meant to guard, e.g. treesource's cycle check before a move. Opening
        # it when SQLAlchemy starts one puts those reads inside. This is SQLAlchemy's
        # documented recipe for SQLite.
        connection.exec_driver_sql("BEGIN")

    return built_engine


engine = _build_engine()

# expire_on_commit=False so a dict built from a row stays readable after commit.
# Otherwise every attribute access after commit re-SELECTs, or raises once closed.
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope():
    """One transaction: commit on success, roll back on any exception, always close.

    Never nest these. The pool holds a single connection, so an inner scope would wait
    for the connection the outer scope is holding and time out after POOL_TIMEOUT_SECONDS.

    Never do network I/O inside one either (no socketio.emit, no requests call). That
    yields to the hub while holding both the only connection and an open transaction,
    so one slow client stalls every other database user. Serialise inside, emit outside.
    """
    session = SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def backup_bytes():
    """A consistent copy of the whole database, as the bytes of a standalone SQLite file.

    Copying the file itself isn't safe: in WAL mode the newest commits sit in the -wal
    file (on the test app, all of them did), and a write during the copy would tear it.
    SQLite's backup API reads both, as one snapshot. It runs on the single pooled
    connection, which the pool hands out only between transactions, so it never sees half
    of one, and no write can happen until it's done. That takes milliseconds: it copies
    local pages, with no network I/O. The bytes are returned with no transaction or
    connection held, so the caller may upload them.
    """
    with tempfile.TemporaryDirectory() as directory:
        copy_path = os.path.join(directory, 'backup.db')
        copy_connection = sqlite3.connect(copy_path)
        try:
            raw_connection = engine.raw_connection()
            try:
                raw_connection.driver_connection.backup(copy_connection)
            finally:
                raw_connection.close()
            # The copy keeps the WAL flag from the original's header, so opening it
            # would create -wal and -shm files next to it. DELETE makes it one file.
            copy_connection.execute('PRAGMA journal_mode=DELETE')
            check = copy_connection.execute('PRAGMA quick_check').fetchall()
            if check != [('ok',)]:
                raise RuntimeError(f'The copy of {EnvironmentConfig.get_database_path()} failed quick_check: {check}')
        finally:
            copy_connection.close()
        with open(copy_path, 'rb') as copy_file:
            return copy_file.read()


@contextmanager
def migration_connection():
    """A connection for schema changes: foreign keys off, one transaction, checked before commit.

    Alembic's batch mode rebuilds a table: it creates a copy, copies the rows over, drops
    the original and renames the copy. With foreign keys on, that DROP first deletes
    every row, and ON DELETE CASCADE deletes everything that references them: rebuilding
    node would empty rule. SQLite ignores PRAGMA foreign_keys inside a transaction, so it
    is turned off on the driver connection before SQLAlchemy begins one, and
    foreign_key_check does the checking before the commit instead.

    A rebuild also loses AUTOINCREMENT, unless the revision passes
    table_kwargs={'sqlite_autoincrement': True}, and the table's counter, so deleted ids
    would come back. See _keep_autoincrement_counters.
    """
    with engine.connect() as connection:
        driver_connection = connection.connection.driver_connection
        driver_connection.execute('PRAGMA foreign_keys=OFF')
        try:
            with connection.begin():
                counters_before = _autoincrement_counters(connection)
                yield connection
                _keep_autoincrement_counters(connection, counters_before)
                violations = connection.exec_driver_sql('PRAGMA foreign_key_check').fetchall()
                if violations:
                    raise RuntimeError(
                        f'Rolled back: the migration left rows whose foreign keys point nowhere: {violations}'
                    )
        finally:
            # The pool hands this same connection to the app afterwards, and the connect
            # event that turned foreign keys on doesn't run again for it.
            driver_connection.execute('PRAGMA foreign_keys=ON')


def _autoincrement_counters(connection):
    """{table: highest id ever handed out} for every table declared AUTOINCREMENT."""
    tables = [
        name for name, sql in connection.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
        if sql and re.search(r'\bAUTOINCREMENT\b', sql, re.IGNORECASE)
    ]
    if not tables:
        return {}
    counters = dict(connection.exec_driver_sql('SELECT name, seq FROM sqlite_sequence').fetchall())
    return {table: counters.get(table, 0) for table in tables}


def _keep_autoincrement_counters(connection, counters_before):
    """Refuse a revision that dropped AUTOINCREMENT, and restore counters a rebuild reset.

    A batch rebuild copies the rows into a new table, whose counter only reaches the
    highest id still there: the ids of rows deleted since would be handed out again.
    """
    counters_after = _autoincrement_counters(connection)
    existing_tables = {
        row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    for table, counter in counters_before.items():
        if table not in existing_tables:
            # Dropped or renamed by a revision.
            continue
        if table not in counters_after:
            raise RuntimeError(
                f'Rolled back: a revision rebuilt {table} without AUTOINCREMENT, so SQLite would reuse the ids of '
                f"deleted rows. Pass table_kwargs={{'sqlite_autoincrement': True}} to batch_alter_table."
            )
        if counters_after[table] < counter:
            updated = connection.exec_driver_sql(
                'UPDATE sqlite_sequence SET seq = ? WHERE name = ?', (counter, table)
            ).rowcount
            if not updated:
                connection.exec_driver_sql('INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)', (table, counter))


def schema_of(connection):
    """Every table and index as sqlite_master stores it, leaving out Alembic's own table.

    Runs of whitespace count as one space, so only the statements' content is compared,
    not their layout.
    """
    rows = connection.exec_driver_sql(
        "SELECT type, name, tbl_name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite\\_%' ESCAPE '\\' AND tbl_name != 'alembic_version' "
        "ORDER BY type, name"
    ).fetchall()
    return [(row_type, name, table_name, _normalize_sql(sql)) for row_type, name, table_name, sql in rows]


def _normalize_sql(sql):
    if sql is None:
        return None
    sql = re.sub(r'\s+', ' ', sql)
    return re.sub(r' ?([(),]) ?', r'\1', sql).strip()


def _alembic_config(connection):
    # No alembic.ini: that file is for the command line, and its logging section would
    # replace the app's logging.
    config = Config()
    config.set_main_option('script_location', MIGRATIONS_DIRECTORY)
    config.attributes['connection'] = connection
    return config


def _current_revision(connection):
    return MigrationContext.configure(connection).get_current_revision()


def _baseline_schema():
    """The schema BASELINE_REVISION builds, in a scratch in-memory database."""
    baseline_engine = create_engine('sqlite://')
    try:
        with baseline_engine.begin() as connection:
            command.upgrade(_alembic_config(connection), BASELINE_REVISION)
            return schema_of(connection)
    finally:
        baseline_engine.dispose()


def _stamp_if_made_by_create_all(connection, config):
    """Stamp a database that create_all made with the baseline revision.

    Before Alembic, create_all made the schema, so such a database has tables but no
    alembic_version. Its schema has to be exactly the baseline's: a stamp tells Alembic
    which schema the database has, and every later revision builds on that. Anything
    else stops the startup with the database untouched. Returns whether it stamped.
    """
    existing_schema = schema_of(connection)
    if not existing_schema:
        # A new database: the upgrade builds all of it.
        return False
    baseline_schema = _baseline_schema()
    if existing_schema != baseline_schema:
        only_in_database = [entry for entry in existing_schema if entry not in baseline_schema]
        only_in_baseline = [entry for entry in baseline_schema if entry not in existing_schema]
        raise RuntimeError(
            f'{EnvironmentConfig.get_database_path()} has tables but no Alembic revision, and they differ '
            f'from the baseline revision {BASELINE_REVISION}, so it was left as it is. '
            f'Only in the database: {only_in_database}. Only in the baseline: {only_in_baseline}.'
        )
    command.stamp(config, BASELINE_REVISION)
    return True


def _upgrade_to_head():
    with migration_connection() as connection:
        config = _alembic_config(connection)
        stamped = _current_revision(connection) is None and _stamp_if_made_by_create_all(connection, config)
        start_revision = _current_revision(connection)
        command.upgrade(config, 'head')
        new_revision = _current_revision(connection)
    # Printed after the commit, so it only reports what happened.
    if stamped:
        print(f'Database made by create_all, stamped with the baseline revision {start_revision}.')
    if new_revision != start_revision:
        print(f'Database upgraded from revision {start_revision} to {new_revision}.')


def init_database():
    """Create the database file, set its persistent pragmas, and migrate it to the newest revision.

    Kept separate from building the engine because this one touches disk. Call it once
    at startup, from source.sources.init_sources. Migrations run here and not in Fly's
    release_command, because that runs in a temporary machine without the volume.
    """
    database_path = EnvironmentConfig.get_database_path()
    parent_directory = os.path.dirname(database_path)
    if parent_directory:
        os.makedirs(parent_directory, exist_ok=True)

    # journal_mode persists in the file, so this runs once rather than per connection.
    # It must run on a connection with no open transaction: inside one, SQLite returns
    # the old mode and silently does nothing. A raw connection guarantees that.
    raw_connection = engine.raw_connection()
    try:
        cursor = raw_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        journal_mode = cursor.fetchone()[0]
        cursor.close()
        if str(journal_mode).lower() != 'wal':
            raise RuntimeError(f"Could not enable WAL mode on {database_path}; mode is '{journal_mode}'.")
    finally:
        raw_connection.close()

    _upgrade_to_head()
