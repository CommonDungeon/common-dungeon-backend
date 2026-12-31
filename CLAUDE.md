# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Flask + Flask-SocketIO backend for a Discord-integrated D&D web app (`commondnd.com`). Backs onto Firebase Realtime Database, with the item catalog and the rules in SQLite, uses Discord OAuth2 for auth, and is deployed to Fly.io. See `README.md` for the full HTTP API reference (endpoints, auth levels, request/response shapes).

## Run / build / deploy

There is no `requirements.txt` or `pyproject.toml`. The dependency list lives only in the `Dockerfile`:

```
python-dotenv firebase_admin gevent gevent-websocket Flask flask-cors flask-socketio
authlib requests pcloud Flask-Limiter[redis] SQLAlchemy alembic
```

- Local run: `python main.py` (listens on `:8080`). Requires `serviceAccountKey.json` in repo root and a `.env` file with at minimum: `SECRET_KEY`, `FIREBASE_PROJECT`, Discord OAuth vars (`DISCORD_REDIRECT_URI` / `DEV_DISCORD_REDIRECT_URI` / `LOCAL_DISCORD_REDIRECT_URI`), `DISCORD_BOT_SECRET` / `TEST_DISCORD_BOT_SECRET`, `REDIS_URI` (prod only), `PCLOUD_ACCESS_TOKEN` (the pCloud backups), `BACKUP_PASSWORD` (gates the backup endpoints: `GET /download_all_data`, `GET /download_sqlite_backup`, `POST /upload_backup`).
- Tests: `venv/bin/python -m unittest`, from the repo root. They cover the items, the shops, the inventories and the item migration only. `tests/__init__.py` gives the app a scratch SQLite database before any app module is imported, and a test mocks whatever would reach Firebase or Discord. `tools/scratch.py` holds an in-memory Firebase reference for code whose writes have to be read back.
- Docker: `docker build -t common-dnd-backend . && docker run -p 8080:8080 --env-file .env common-dnd-backend`.
- Deploy: `fly deploy`. `fly.toml` has both **test** (`common-dnd-backend-test`, `fra`) and **prod** (`common-dnd-backend`, `ams`) configs in the same file — comments toggle which one is active. Always pair the active `fly.toml` block with the matching `EnvironmentConfig.CURRENT_ENV` (see below) before deploying.
- On Fly the env vars come from Fly secrets, not `.env`, which `.dockerignore` keeps out of the image. An app deployed without them starts with none of its settings, so check `fly secrets list -a <app>` before deploying. Prod needs every key in `.env` except `OPEN_API_KEY` (read by no code); test can also do without `REDIS_URI` (prod only), and needs `PCLOUD_ACCESS_TOKEN` only for `POST /upload_backup`. `fly secrets import --stage -a <app>` reads `NAME=VALUE` lines from stdin and applies them at the next deploy. A new variable goes into `.env` and into both apps (`fly secrets set`).
- One-off scripts: `python run_add_fields.py`, `python examples.py`. They import from the package and reuse `firebase.init_firebase` / `sources.init_sources` — do not run them against prod casually.
  - `run_add_fields.py` edits the old item catalog, Firebase `all_items2`, whatever `CURRENT_ENV` is. The app no longer reads it, but a rollback of the item migration needs it until step 14 of `docs/item-catalog-migration-plan.md`.

## Environment switching

`config/environment.py` is the single source of truth. **`EnvironmentConfig.CURRENT_ENV`** (a hard-coded class attribute, not an env var) selects between `Environment.DEV` / `TEST` / `PROD` and drives:

- Web/CORS origin, OAuth redirect URI, bot secret env-var name.
- Which path prefix the sources use in Firebase (`get_firebase_prefix`): `/dev` for DEV, `/test` for TEST, and none for PROD, whose data is at the root. The old item catalog, `all_items2`, is at the root in every environment.
- Whether the periodic pCloud backup loop is started (`should_enable_backup` — prod only).
- Whether Flask-Limiter uses Redis (`REDIS_URI`) or in-memory storage.

When changing environments you usually edit two things: `CURRENT_ENV` and the active `fly.toml` block.

## Maintenance mode

While the environment variable `MAINTENANCE_MODE` is `1`, every request gets a JSON 503, "Down for maintenance", and new websocket connections are refused. Unset or any other value means off. It's read at startup (`EnvironmentConfig.is_maintenance_mode`), and `request/flaskbase.py` does the refusing.

- **On**: `fly secrets set MAINTENANCE_MODE=1 -a <app>`. **Off**: `fly secrets unset MAINTENANCE_MODE -a <app>`. Each one restarts the app. To have a deploy start in maintenance mode, set it with `--stage` before the deploy.
- It's set only during maintenance, so it's the exception to "a new variable goes into `.env` and into both apps". For a local run: `MAINTENANCE_MODE=1 venv/bin/python main.py`.
- `MAINTENANCE_ENDPOINTS` in `flaskbase.py` lists what still answers: `GET /`, `GET /download_all_data` and `GET /download_sqlite_backup`, the last two still behind `BACKUP_PASSWORD`. `POST /upload_backup` is refused.
- It stops requests, not the app: the startup still migrates the database, and prod's periodic backup loop still runs.
- The refusal has to stay registered before Flask-Limiter, whose key function asks Discord about the token on every request. OPTIONS requests pass, so that the browser's CORS preflight succeeds and the website can read the 503.
- Socket.IO's middleware answers `/socket.io/` before Flask sees the request, so maintenance mode takes it out and Flask refuses those requests too. Don't refuse in a `connect` handler instead: the website's client doesn't retry after that, and open pages would stay disconnected until a reload.
  - A client that opens a websocket without polling first gets the 101 and then an immediate close instead of the 503, because gevent-websocket accepts the upgrade before the app runs.
- The Discord bot can't start during maintenance, because it connects to the websocket once at startup and fails if that's refused. A bot that is already running reconnects by itself afterwards.

## Architecture

Strict layered Python package, no framework or DI — wiring is by import order. **Request → Controller → Provider → Source → Firebase.** Skip layers only when the request is a thin pass-through.

```
main.py
  └─ flaskbase.py     Flask app, SocketIO, CORS, Flask-Limiter, OAuth — single shared `app` instance
      └─ request/*requests.py   Route handlers (`@app.route`); imported for side effects from flaskbase.py
          └─ controller/*       Orchestration / business logic across multiple providers
              └─ provider/*     Domain logic on top of one source area (caching, derived data)
                  └─ source/*   Thin Firebase RTDB wrappers; each holds module-level `db.reference(...)` globals initialized via `init_*_source(prefix)`
                      └─ firebase.py   `firebase_admin.initialize_app` (called once from `sources.init_sources`)
util/, model/        Shared helpers and dataclass-style models (PlayerRole, TokenRarity, Item, Session, …)
```

Key conventions a new file must follow:

- **Source modules use module-level `global` references** set inside `init_*_source(prefix)`, where `prefix` is the environment's Firebase prefix: every path starts with it (`f"{prefix}/players"`). The old catalog's `itemssource.init_items_source()` takes none, and only `run_add_fields.py` calls it. All other sources are initialized in `source/sources.py::init_sources()` — add new sources there or they will be uninitialized at request time.
- **Routes are registered by importing `request/<x>requests.py` for its side effects** at the bottom of `flaskbase.py`. A new request module must be added to that import list or its `@app.route` decorators never run.
- **Auth is enforced by wrapping the handler body in a closure** passed to `requestutils.execute_admin_request` / `_moderator_request` / `_regular_request`. The regular variant passes the validated `token` into the closure; use `requestutils.extract_player_id(token)` to derive the caller's player_id (it cross-checks any `player_id` in the request body against the session and raises on mismatch). Bot-to-bot calls use a static `DISCORD_BOT_SECRET` and bypass session lookup; treat any `Authorization: Bearer <secret>` matching the bot secret as fully privileged.
- **Rate limits**: 600 req/h for users, 5000 req/h for the bot secret (see `flaskbase._limiter_default_limits`). Storage URI is environment-driven; in dev/test it is `memory://` so limits do not survive restarts.
- **Request size**: `MAX_CONTENT_LENGTH` in `flaskbase.py` refuses any body over 2 MB with a JSON 413. A route that knows its size sets `request.max_content_length` lower before the body is first read, as `rulesrequests._execute_rule_edit` does (64 KB).
- **WebSocket**: emits like `refresh_player_messages` go through `flaskbase.socketio` directly from request handlers — there is no broker abstraction.
- **Backups**: `controller/pcloudbackup.launch_periodic_backup` is started as a `socketio.start_background_task` in `main.py` only when `should_enable_backup()` is true (prod). Every 24h it uploads two files with one timestamp to pCloud: a dump of the entire Firebase tree (`<timestamp>_firebase_backup_all_data.json`) and a copy of the SQLite database (`<timestamp>_sqlite_backup_commondnd.db`). The next run is due 24h after Firebase's `{prefix}/last_backup`, which only a successful run updates, so a machine that Fly stopped and started again picks up where it left off. A failed run is logged with its traceback, and retried 24h later.
  - pCloud's API no longer accepts email and password. The backup logs in with the OAuth2 token `PCLOUD_ACCESS_TOKEN`, made with a pCloud OAuth2 app.
  - The pcloud library returns pCloud's errors as `{"result": <non-zero>}` instead of raising, so `pcloudbackup` checks every answer. It also sends the token in the URL of GET requests, so anything it logs or returns about a failure goes through `pcloudbackup.redact`.
  - Prod uploads to `/DnD/common_dnd/development/bot_firebase_backup`; test and dev to that path plus `_test` or `_dev`, created on their first upload.
  - `POST /upload_backup` runs one backup now in any environment, for example on the test app, where the loop doesn't run. It doesn't touch `last_backup`.
  - The SQLite copy is made with SQLite's backup API (`database.backup_bytes`), on the single pooled connection, so it never sees half a transaction. It's a standalone file in rollback-journal mode, with the `-wal` contents included. `GET /download_sqlite_backup` returns the same copy.

## SQLite

The Element Tree, whose first use is the rules document (`request/rulesrequests.py`), and the item catalog are stored in SQLite through SQLAlchemy, not Firebase. Inventories, reserved items and the magic shop are in Firebase, and refer to items by `item_id`.

- `db/database.py` builds the engine at import time, with a single pooled connection on purpose; `db/tables.py` holds the schema. `source/treesource.py` and `source/itemtablesource.py` have no `init_*` function: `sources.init_sources()` calls `database.init_database()` first, which creates the file and migrates it to the newest Alembic revision.
- `source/treesource.py` is generic over node types. Validation specific to one type, such as the rule name and body length limits, belongs in that type's request module (`request/rulesrequests.py`), not in treesource.
- **Items** are the `item` table, read through `source/itemtablesource.py` (`get_items` takes the filters). `source/itemssource.py` is the old Firebase catalog, `all_items2`, which the app no longer reads.
  - The shop rules are `get_static_shop_items` and `get_random_shop_pool` in `provider/itemsprovider.py`. The table's CHECK constraints guarantee what they rely on: an item that isn't banned has a token price, and a common that isn't banned is `always_available`.
  - Never delete a row. An item that leaves the catalog gets `in_catalog = false`, and `get_items` leaves it out by default. Items only players own are rows like that too, with `origin` `player_copy` or `dummy`.
  - `venv/bin/python tools/import_items.py <catalog>` replaces the catalog of the database `CURRENT_ENV` selects. It's a dry run without `--apply`. An environment whose `item` table is empty has empty shops, and `POST /generate_magic_shop` fails there. Check a new catalog with `tools/check_items_json.py` first.
- **Item references**: an entry in Firebase stores `item_id`, the `rarity` and `rarity_level` it was bought at, and its own fields (`INVENTORY_ENTRY_FIELDS` in `playerssource`, `SHOP_ENTRY_FIELDS` in `magicshopsource`). Everything else about the item comes from its row.
  - Only `playerssource` and `magicshopsource` know this format. They read through `itemtablesource.fill_in_items` and write through `to_item_references`, so the rest of the app, the website and the bot see whole items. A new entry field has to be added to those tuples, or it's dropped when the entry is written.
  - The entry's own rarity wins over the row's: refunds depend on it, and a banned row may have no token price, which `rarity_strings_to_rarity` can't load.
  - The bot reads whole players and sends them back through `POST /update_in_players`, without the fields it doesn't know. So an entry without `item_id` is matched to a row by name, and gets a new row if there is none.
  - Until step 14 of `docs/item-catalog-migration-plan.md`, entries may also be in the old format, a whole copy without `item_id`. They read as they are, and become references when their player or the shop is next written.
  - `tools/migrate_items_to_sql.py` converts all of an environment's old entries at once. It's a dry run without `--apply`, on a scratch database and a dump (`--dump`) or the live data (`--live`). `--apply` runs only in maintenance mode and for `CURRENT_ENV`, because item ids belong to one environment's database.
    - `--restore DUMP` undoes it, for a rollback to the code before references: it puts these lists back exactly as they are in the Firebase dump taken just before the migration, removes the ones that dump doesn't have, and writes nothing else. It's a dry run without `--apply` too, with the same conditions.
    - Purchases, sales and other inventory changes since the dump are lost, while tokens stay as they are. The report lists them per player, with names from the item table, so run it before the table is downgraded.
- Every transaction goes through `database.session_scope()`. Never nest one inside another: the inner one waits for the only connection until the pool times out. Never do network I/O inside one (`socketio.emit`, `requests`, Firebase), because every other database user waits on the connection meanwhile. Read inside, emit after.
- The file is `data/commondnd.db` in the repo in DEV, and `/data/commondnd.db` in TEST and PROD (`EnvironmentConfig.get_database_path`).
- **Migrations** are Alembic revisions in `db/migrations/versions/`. `database.init_database()` upgrades the file to the newest one at every startup, in one transaction: a failing revision rolls back the whole run and stops the startup. They can't run in Fly's `release_command`, which runs in a temporary machine without the volume.
  - Databases that `create_all` made before Alembic (dev, test and prod had one each) are stamped with the baseline revision `ae9ab685406f` instead, never re-created. The stamp happens only if their schema is exactly the baseline's. Otherwise the startup stops and the file stays as it is.
  - A database at a revision this code doesn't have, migrated by a newer deploy, also stops the startup. Rolling back past a revision therefore needs a downgrade, or a restored backup, before the old image is deployed.
- **SQLite and batch mode**: SQLite can alter little in place, so `env.py` sets `render_as_batch=True`, and a change to an existing table rebuilds it: create a copy, copy the rows, drop the old table, rename the copy. The rebuild finds constraints by name, which is why `tables.py` names them all.
  - Migrations run with foreign keys off, or dropping `node` would cascade-delete every rule. `PRAGMA foreign_key_check` runs before the commit instead (`database.migration_connection`).
  - A rebuild loses `AUTOINCREMENT`. For `node`, and any other table that has it, pass `table_kwargs={'sqlite_autoincrement': True}` to `batch_alter_table`; without it the run is rolled back. The id counter is restored automatically.
- **A new revision:**
  1. Change `db/tables.py`, naming every constraint and index.
  2. Start the app once (`venv/bin/python main.py`), so the dev database is at the newest revision.
  3. Run `venv/bin/alembic revision --autogenerate -m "<what changes>"` from the repo root. It compares `tables.py` with the dev database and writes `db/migrations/versions/<date>_<rev>_<slug>.py`.
  4. Read the file and fix it. Autogenerate misses changed CHECK constraints, `AUTOINCREMENT` and server defaults, and turns a rename into a drop plus an add, which loses the data. Data changes are written by hand (`op.execute`, `op.get_bind()`).
  5. Run `venv/bin/python tools/check_migrations.py`. It checks that the migrations alone build the same schema as `create_all`, statement by statement. If only the order of constraints differs, list them in the revision in `tables.py`'s order.
  6. Start the app again to apply the revision to dev.
  7. Before deploying, take a consistent snapshot of the target database (`GET /download_sqlite_backup`, or the sqlite3 backup API; never a file copy) and run `venv/bin/python tools/check_migrations.py --upgrade-copy <snapshot>`. That check expects no change at all, so for a revision that changes something, read its output as a report.
- **The command line** (`venv/bin/alembic`, set up in `alembic.ini`) works on the database `CURRENT_ENV` selects, like the app. Use it for `revision`, `check`, `history`, `current` and `upgrade <from>:<to> --sql`. Leave `upgrade` to the startup: only the startup stamps a `create_all` database. Never `downgrade` a database that matters without a backup: the baseline's downgrade drops every rule, and the `item` revision's every item.
- On Fly the file lives on a volume named `commondnd_data`, mounted at `/data` by `[mounts]` in `fly.toml`: test's is in `fra`, prod's in `ams`. `fly deploy` doesn't create volumes, so a new app needs `fly volumes create` first. A volume serves one machine, so each app must run exactly one: a second machine would get a separate volume and a separate database. Fly snapshots volumes daily and keeps them 5 days, and prod's daily pCloud backup uploads a copy of the file (see Backups).

## Things that are easy to get wrong

- The Firebase service account file (`serviceAccountKey.json`) is read from `cwd`, so always run from the repo root.
- `gevent.monkey.patch_all()` must remain the very first import in `main.py` — moving it breaks SocketIO and Flask-Limiter Redis under load.
- `sources.init_sources()` must run before any request handler executes; the module-level globals it sets are otherwise undefined.
- All three environments' data live in the same Firebase project, DEV's under `/dev`, TEST's under `/test` and PROD's at the root. Only `Environment.PROD` writes to the root, except for the old item catalog, `all_items2`, which `run_add_fields.py` edits in any environment.
- `controller/authorization.py::check_common_authority` checks both `DISCORD_BOT_SECRET` and `TEST_DISCORD_BOT_SECRET` from the env directly (not via `EnvironmentConfig`), so both must be set if you want bot calls to work in either env.