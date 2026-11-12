from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
import os

from config.environment import EnvironmentConfig
from db.tables import Base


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


def init_database():
    """Create the database file, set its persistent pragmas, and create missing tables.

    Kept separate from building the engine because this one touches disk. Call it once
    at startup, from source.sources.init_sources.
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

    # create_all only ever creates MISSING TABLES. It will not add a column, change a
    # type, or add an index or constraint to a table that already exists. While the
    # schema is still in flux, delete the database file after changing tables.py.
    # Alembic replaces this before anything ships.
    Base.metadata.create_all(engine)
