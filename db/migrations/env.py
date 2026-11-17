from logging.config import fileConfig

from alembic import context

from db import database
from db.tables import Base


config = context.config

# Only the command line has an ini file. The app runs Alembic without one, so its own
# logging is never reconfigured: fileConfig would silence every logger it doesn't list.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        # SQLite can't alter most of a table in place. Batch mode rebuilds the table
        # instead, which is why every constraint in tables.py has a name.
        render_as_batch=True,
    )
    # The connection is already in database.migration_connection()'s transaction, so
    # this opens none of its own: every revision in one run commits or rolls back
    # together, and SQLite's DDL is transactional.
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    # database.init_database() passes its connection in, so that the stamp of an old
    # database and the upgrade share one transaction.
    connection = config.attributes.get('connection')
    if connection is not None:
        _run_migrations(connection)
        return
    with database.migration_connection() as connection:
        _run_migrations(connection)


def run_migrations_offline():
    # `alembic upgrade <from>:<to> --sql` prints the SQL instead of running it.
    context.configure(
        url=str(database.engine.url),
        target_metadata=Base.metadata,
        render_as_batch=True,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
