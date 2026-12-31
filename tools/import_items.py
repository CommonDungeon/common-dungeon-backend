"""Import an item catalog into the item table of the SQLite database that CURRENT_ENV selects.

Run from the repo root with the project venv, or on the Fly machine:

    venv/bin/python tools/import_items.py CATALOG [--legacy-shops] [--apply]

Without --apply it's a dry run: it does the whole import, prints what would change, and takes it back.

CATALOG may be in any of these shapes:
  - the catalog itself: {"<name>": {item}, ...} or [{item}, ...]
  - a wrapper holding it: {"all_items2": ...} (a Firebase export), or any other single key such as
    {"items": ...} or {"items_2026": ...}
  - a full Firebase dump (`GET /download_all_data`, the pCloud backups): its root `all_items2` is used
  - a 5etools item file ({"item": [...], "itemGroup": [...]}): converted with the same steps as
    `itemssource.init_in_firebase`
  - `firebase`: the live all_items2, read-only (needs `.env` and `serviceAccountKey.json`)
  - `sqlite:<path>`: the catalog in another database file, read-only

Items are matched by name, ignoring capitalization. The ones that exist are updated, the others are created,
and catalog items that aren't in CATALOG leave the catalog, but their rows stay, because inventories may
refer to them. The item table checks every item (db/tables.py): if it refuses any, all of them are listed and
nothing is written.

--legacy-shops is for today's all_items2, which was made for the old shop rules. It keeps what each shop sells:
every minor item and every common becomes always_available, and every '+4' item becomes banned.

The app can keep running: it reads items from the database on every request. It has to have started once with
this code, because its startup creates the item table.

Exit status: 0 when the import works, 1 when the table refuses an item, 2 on bad input.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine, inspect  # noqa: E402

from config.environment import EnvironmentConfig  # noqa: E402
from db import database  # noqa: E402
from source import itemssource, itemtablesource  # noqa: E402
from source.sourcefields import (  # noqa: E402
    ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_BANNED, ITEM_FIELD_DESCRIPTION, ITEM_FIELD_ID, ITEM_FIELD_NAME,
    ITEM_FIELD_RARITY, ITEM_FIELD_RARITY_LEVEL,
)
from util import utils  # noqa: E402

SQLITE_PREFIX = "sqlite:"
PLUS_4 = re.compile(r"\+\s*4")


class InputError(Exception):
    pass


# ---------------------------------------------------------------- loading

@dataclass
class Dataset:
    label: str
    shape: str
    entries: list[tuple[Optional[str], object]]  # (key in the JSON, or None for list entries; raw item)
    dump: Optional[dict] = None  # the whole Firebase tree, when the input was a full dump
    converted: bool = False  # converted from a 5etools file
    notes: list[str] = field(default_factory=list)
    conversion_errors: list[str] = field(default_factory=list)


def load_dataset(source: str, env: str) -> Dataset:
    duplicate_keys: list[str] = []

    def remember_duplicate_keys(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                duplicate_keys.append(key)
            seen.add(key)
        return dict(pairs)

    if source == "firebase":
        data = fetch_from_firebase(env)
    elif source.startswith(SQLITE_PREFIX):
        data = read_from_sqlite(source.removeprefix(SQLITE_PREFIX))
    else:
        path = Path(source)
        if not path.is_file():
            raise InputError(f"{source}: no such file")
        try:
            with path.open(encoding="utf-8") as file:
                data = json.load(file, object_pairs_hook=remember_duplicate_keys)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise InputError(f"{source}: not valid JSON: {exc}")

    dataset = unwrap(source, data)
    if source == "firebase":
        dataset.shape = f"live database, read-only, players from {env}"
    elif source.startswith(SQLITE_PREFIX):
        dataset.shape = "item table, read-only"
    if duplicate_keys:
        dataset.notes.append(
            "The file repeats these object keys; JSON keeps only the last value of each, so the earlier "
            f"ones are silently gone: {', '.join(repr(k) for k in sorted(set(duplicate_keys)))}")
    return dataset


def unwrap(label: str, data) -> Dataset:
    if isinstance(data, dict) and isinstance(data.get("item"), list):
        converted, errors = convert_5etools(data)
        dataset = Dataset(label, "5etools item file, converted as itemssource.init_in_firebase does",
                          [(None, item) for item in converted], converted=True)
        dataset.conversion_errors = errors
        return dataset
    dump = None
    shape = None
    catalog = data
    if isinstance(data, dict) and "all_items2" in data:
        dump = data if len(data) > 1 else None
        shape = "full Firebase dump (root all_items2)" if dump else '{"all_items2": ...} export'
        catalog = data["all_items2"]
    elif isinstance(data, dict) and len(data) == 1 and looks_like_catalog(next(iter(data.values()))):
        key = next(iter(data))
        shape = f'{{"{key}": ...}} wrapper'
        catalog = data[key]

    if isinstance(catalog, dict):
        entries = list(catalog.items())
        if entries and sum(isinstance(v, dict) for _, v in entries) < len(entries) / 2:
            raise InputError(f"{label}: a JSON object, but its values aren't items. Expected a catalog keyed by "
                             "name, a list of items, or one of the wrappers listed in --help.")
        shape = shape or "catalog keyed by name"
    elif isinstance(catalog, list):
        entries = [(None, item) for item in catalog if item is not None]
        shape = (shape + ", as a list") if shape else "list of items"
    else:
        raise InputError(f"{label}: no item catalog found (top level is {type(data).__name__})")
    return Dataset(label, shape, entries, dump=dump)


def looks_like_catalog(value) -> bool:
    """A list of objects, or an object whose values are mostly objects (an item's own values mostly aren't)."""
    values = value if isinstance(value, list) else list(value.values()) if isinstance(value, dict) else []
    return bool(values) and sum(isinstance(v, dict) for v in values) >= len(values) / 2


def convert_5etools(data: dict) -> tuple[list, list[str]]:
    """The steps of itemssource.init_in_firebase minus the Firebase write, item by item so a crash names its item."""
    converted: list = []
    errors: list[str] = []
    for item in data.get("item") or []:
        try:
            itemssource.append_new_item(converted, item)
        except Exception as exc:
            errors.append(f"{describe_raw(item)}: {type(exc).__name__}: {exc}")
    for group in data.get("itemGroup") or []:
        try:
            if itemssource.field_items in group and len(group[itemssource.field_items]) > 0 \
                    and itemssource.field_entries in group:
                for specific_name in group[itemssource.field_items]:
                    item_copy = copy.deepcopy(group)
                    item_copy[itemssource.field_name] = specific_name.split("|")[0]
                    itemssource.append_new_item(converted, item_copy)
        except Exception as exc:
            errors.append(f"group {describe_raw(group)}: {type(exc).__name__}: {exc}")
    converted.extend(itemssource.manually_inserted_items())
    return converted, errors


def describe_raw(item) -> str:
    return repr(item.get("name")) if isinstance(item, dict) else f"<{type(item).__name__}>"


@contextlib.contextmanager
def live_firebase():
    """The root of the live Firebase database, for as long as the with block runs."""
    import firebase_admin
    from dotenv import load_dotenv
    from firebase_admin import db
    import firebase

    load_dotenv(REPO_ROOT / ".env")
    project = os.getenv("FIREBASE_PROJECT")
    if not project:
        raise InputError("FIREBASE_PROJECT isn't set (.env)")
    working_directory = os.getcwd()
    os.chdir(REPO_ROOT)  # firebase.init_firebase reads serviceAccountKey.json from the working directory
    try:
        firebase.init_firebase(project)
    finally:
        os.chdir(working_directory)
    try:
        yield db.reference()
    finally:
        firebase_admin.delete_app(firebase_admin.get_app())


def fetch_from_firebase(env: str) -> dict:
    """Reads the catalog and the data that holds item copies. Only .get() calls."""
    with live_firebase() as root:
        data = {"all_items2": root.child("all_items2").get()}
        player_data = {path: root.child(f"test/{path}" if env == "test" else path).get()
                       for path in ("players", "player_inventories", "magic_shop_items")}
        if env == "test":
            data["test"] = player_data
        else:
            data.update(player_data)
        return data


def read_from_sqlite(path: str) -> list[dict]:
    """The catalog in a database file, without the ids, which belong to that file."""
    if not Path(path).is_file():
        raise InputError(f"{path}: no such file")
    engine = create_engine(f"sqlite:///file:{quote(path)}?mode=ro&uri=true")
    if not inspect(engine).has_table("item"):
        raise InputError(f"{path}: has no item table")
    database.SessionFactory.configure(bind=engine)
    try:
        items = itemtablesource.get_items()
    finally:
        database.SessionFactory.configure(bind=database.engine)
        engine.dispose()
    for item in items:
        del item[ITEM_FIELD_ID]
    return items


def index_by_name(entries) -> dict:
    """{name: item} for every object with a string name; a later duplicate replaces an earlier one, as a write would."""
    return {item[ITEM_FIELD_NAME]: item for _, item in entries
            if isinstance(item, dict) and isinstance(item.get(ITEM_FIELD_NAME), str)}


# ---------------------------------------------------------------- import

def check_item_table():
    database_path = EnvironmentConfig.get_database_path()
    # The file first, because connecting to a missing one would create it.
    if not os.path.isfile(database_path) or not inspect(database.engine).has_table("item"):
        raise InputError(f"{database_path} has no item table. Start the app once: its startup creates it")


def keep_legacy_shops(items: list[dict]):
    """Marks today's catalog so that the new shop rules sell what the old ones did (plan Q14)."""
    for item in items:
        if str(item.get(ITEM_FIELD_RARITY)).lower() == utils.COMMON \
                or str(item.get(ITEM_FIELD_RARITY_LEVEL)).lower() == utils.TYPE_MINOR:
            item[ITEM_FIELD_ALWAYS_AVAILABLE] = True
        if PLUS_4.search(str(item.get(ITEM_FIELD_NAME))):
            item[ITEM_FIELD_BANNED] = True


def items_to_import(dataset: Dataset) -> list[dict]:
    if dataset.conversion_errors:
        raise InputError("The 5etools conversion fails on: " + "; ".join(dataset.conversion_errors))
    if dataset.converted:
        # 5etools lists some items in several books. The last one counts, as in init_in_firebase.
        return list(index_by_name(dataset.entries).values())
    not_objects = [key if key is not None else f"entry #{position}"
                   for position, (key, item) in enumerate(dataset.entries) if not isinstance(item, dict)]
    if not_objects:
        raise InputError(f"These entries aren't objects: {', '.join(not_objects)}")
    if not dataset.entries:
        raise InputError(f"{dataset.label}: the catalog is empty, so every item would leave it")
    return [item for _, item in dataset.entries]


def print_changes(result: dict):
    print(f"\nCreated ({len(result['created'])})")
    for name in result["created"]:
        print(f"  - {name}")
    print(f"\nUpdated ({len(result['updated'])})")
    for name, changes in result["updated"].items():
        # A description is too long to print twice.
        print(f"  - {name}: " + ", ".join(
            field_name if field_name == ITEM_FIELD_DESCRIPTION else f"{field_name} {before!r} -> {after!r}"
            for field_name, (before, after) in changes.items()))
    print(f"\nRetired: they leave the catalog, but their rows stay ({len(result['retired'])})")
    for name in result["retired"]:
        print(f"  - {name}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("catalog", help="the catalog JSON, 'firebase' or 'sqlite:<path>'")
    parser.add_argument("--legacy-shops", action="store_true",
                        help="keep what each shop sells when importing today's all_items2")
    parser.add_argument("--apply", action="store_true", help="write the changes; without it nothing is written")
    args = parser.parse_args(argv)

    try:
        check_item_table()
        dataset = load_dataset(args.catalog, env="prod")
        items = items_to_import(dataset)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Catalog: {dataset.label} ({dataset.shape}, {len(items)} items)")
    print(f"Database: {EnvironmentConfig.get_database_path()} ({EnvironmentConfig.CURRENT_ENV.value})")
    for note in dataset.notes:
        print(f"Note: {note}")

    if args.legacy_shops:
        keep_legacy_shops(items)
    result = itemtablesource.import_catalog(items, dry_run=not args.apply)
    if result["refused"]:
        print(f"\nRefused by the item table ({len(result['refused'])})")
        for name, reason in result["refused"]:
            print(f"  - {name}: {reason}")
        print("\nNothing was written. Fix these items first.")
        return 1
    print_changes(result)
    print("\nWritten." if args.apply else "\nDry run: nothing was written. Pass --apply to write it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
