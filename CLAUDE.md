# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Flask + Flask-SocketIO backend for a Discord-integrated D&D web app (`commondnd.com`). Backs onto Firebase Realtime Database, uses Discord OAuth2 for auth, and is deployed to Fly.io. See `README.md` for the full HTTP API reference (endpoints, auth levels, request/response shapes).

## Run / build / deploy

There is no `requirements.txt`, `pyproject.toml`, or test suite. The dependency list lives only in the `Dockerfile`:

```
python-dotenv firebase_admin gevent gevent-websocket Flask flask-cors flask-socketio
authlib requests pcloud Flask-Limiter[redis] SQLAlchemy
```

- Local run: `python main.py` (listens on `:8080`). Requires `serviceAccountKey.json` in repo root and a `.env` file with at minimum: `SECRET_KEY`, `FIREBASE_PROJECT`, Discord OAuth vars (`DISCORD_REDIRECT_URI` / `DEV_DISCORD_REDIRECT_URI` / `LOCAL_DISCORD_REDIRECT_URI`), `DISCORD_BOT_SECRET` / `TEST_DISCORD_BOT_SECRET`, `REDIS_URI` (prod only), `PCLOUD_USER` / `PCLOUD_PASS` (prod backup only), `BACKUP_PASSWORD` (gates `GET /download_all_data`).
- Docker: `docker build -t common-dnd-backend . && docker run -p 8080:8080 --env-file .env common-dnd-backend`.
- Deploy: `fly deploy`. `fly.toml` has both **test** (`common-dnd-backend-test`, `fra`) and **prod** (`common-dnd-backend`, `ams`) configs in the same file — comments toggle which one is active. Always pair the active `fly.toml` block with the matching `EnvironmentConfig.CURRENT_ENV` (see below) before deploying.
- On Fly the env vars come from Fly secrets, not `.env`, which `.dockerignore` keeps out of the image. An app deployed without them starts with none of its settings, so check `fly secrets list -a <app>` before deploying. Prod needs every key in `.env` except `OPEN_API_KEY` (read by no code); test can also do without `REDIS_URI` and `PCLOUD_USER` / `PCLOUD_PASS` (prod only). `fly secrets import --stage -a <app>` reads `NAME=VALUE` lines from stdin and applies them at the next deploy. A new variable goes into `.env` and into both apps (`fly secrets set`).
- One-off scripts: `python run_add_fields.py` (data migrations), `python examples.py`. They import from the package and reuse `firebase.init_firebase` / `sources.init_sources` — do not run them against prod casually.

## Environment switching

`config/environment.py` is the single source of truth. **`EnvironmentConfig.CURRENT_ENV`** (a hard-coded class attribute, not an env var) selects between `Environment.DEV` / `TEST` / `PROD` and drives:

- Web/CORS origin, OAuth redirect URI, bot secret env-var name.
- Whether sources read from `/test/...` or root in Firebase (`should_use_test_data_sources` is true for DEV and TEST).
- Whether the periodic pCloud backup loop is started (`should_enable_backup` — prod only).
- Whether Flask-Limiter uses Redis (`REDIS_URI`) or in-memory storage.

When changing environments you usually edit two things: `CURRENT_ENV` and the active `fly.toml` block.

## Architecture

Strict layered Python package, no framework or DI — wiring is by import order. **Request → Controller → Provider → Source → Firebase.** Skip layers only when the request is a thin pass-through.

```
main.py
  └─ flaskbase.py     Flask app, SocketIO, CORS, Flask-Limiter, OAuth — single shared `app` instance
      └─ request/*requests.py   Route handlers (`@app.route`); imported for side effects from flaskbase.py
          └─ controller/*       Orchestration / business logic across multiple providers
              └─ provider/*     Domain logic on top of one source area (caching, derived data)
                  └─ source/*   Thin Firebase RTDB wrappers; each holds module-level `db.reference(...)` globals initialized via `init_*_source(is_test)`
                      └─ firebase.py   `firebase_admin.initialize_app` (called once from `sources.init_sources`)
util/, model/        Shared helpers and dataclass-style models (PlayerRole, TokenRarity, Item, Session, …)
```

Key conventions a new file must follow:

- **Source modules use module-level `global` references** set inside `init_*_source(is_test)`. The `is_test` flag prefixes the Firebase path with `/test`. All sources are initialized in `source/sources.py::init_sources()` — add new sources there or they will be uninitialized at request time.
- **Routes are registered by importing `request/<x>requests.py` for its side effects** at the bottom of `flaskbase.py`. A new request module must be added to that import list or its `@app.route` decorators never run.
- **Auth is enforced by wrapping the handler body in a closure** passed to `requestutils.execute_admin_request` / `_moderator_request` / `_regular_request`. The regular variant passes the validated `token` into the closure; use `requestutils.extract_player_id(token)` to derive the caller's player_id (it cross-checks any `player_id` in the request body against the session and raises on mismatch). Bot-to-bot calls use a static `DISCORD_BOT_SECRET` and bypass session lookup; treat any `Authorization: Bearer <secret>` matching the bot secret as fully privileged.
- **Rate limits**: 600 req/h for users, 5000 req/h for the bot secret (see `flaskbase._limiter_default_limits`). Storage URI is environment-driven; in dev/test it is `memory://` so limits do not survive restarts.
- **Request size**: `MAX_CONTENT_LENGTH` in `flaskbase.py` refuses any body over 2 MB with a JSON 413. A route that knows its size sets `request.max_content_length` lower before the body is first read, as `rulesrequests._execute_rule_edit` does (64 KB).
- **WebSocket**: emits like `refresh_player_messages` go through `flaskbase.socketio` directly from request handlers — there is no broker abstraction.
- **Backups**: `controller/pcloudbackup.launch_periodic_backup` is started as a `socketio.start_background_task` in `main.py` only when `should_enable_backup()` is true. It dumps the entire Firebase tree to pCloud every 24h.

## SQLite

The Element Tree, whose first use is the rules document (`request/rulesrequests.py`), is stored in SQLite through SQLAlchemy, not Firebase.

- `db/database.py` builds the engine at import time, with a single pooled connection on purpose; `db/tables.py` holds the schema. `source/treesource.py` has no `init_*` function: `sources.init_sources()` calls `database.init_database()` first, which creates the file and any missing tables.
- `source/treesource.py` is generic over node types. Validation specific to one type, such as the rule name and body length limits, belongs in that type's request module (`request/rulesrequests.py`), not in treesource.
- Every transaction goes through `database.session_scope()`. Never nest one inside another: the inner one waits for the only connection until the pool times out. Never do network I/O inside one (`socketio.emit`, `requests`, Firebase), because every other database user waits on the connection meanwhile. Read inside, emit after.
- The file is `data/commondnd.db` in the repo in DEV, and `/data/commondnd.db` in TEST and PROD (`EnvironmentConfig.get_database_path`). `create_all` only adds missing tables, so delete the dev file after changing `tables.py`; there is no Alembic yet.
- On Fly the file lives on a volume named `commondnd_data`, mounted at `/data` by `[mounts]` in `fly.toml`: test's is in `fra`, prod's in `ams`. `fly deploy` doesn't create volumes, so a new app needs `fly volumes create` first. A volume serves one machine, so each app must run exactly one: a second machine would get a separate volume and a separate database. Fly snapshots volumes daily and keeps them 5 days, but nothing else backs the file up yet; the pCloud backup covers Firebase only.

## Things that are easy to get wrong

- The Firebase service account file (`serviceAccountKey.json`) is read from `cwd`, so always run from the repo root.
- `gevent.monkey.patch_all()` must remain the very first import in `main.py` — moving it breaks SocketIO and Flask-Limiter Redis under load.
- `sources.init_sources()` must run before any request handler executes; the module-level globals it sets are otherwise undefined.
- Test vs prod data live in the same Firebase project under different path prefixes (`/test/...` vs root). DEV and TEST both point at `/test`; only `Environment.PROD` writes to root.
- `controller/authorization.py::check_common_authority` checks both `DISCORD_BOT_SECRET` and `TEST_DISCORD_BOT_SECRET` from the env directly (not via `EnvironmentConfig`), so both must be set if you want bot calls to work in either env.