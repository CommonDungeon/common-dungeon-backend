"""Turn the item copies in Firebase into references to the item table.

Run from the repo root with the project venv, or on the Fly machine:

    venv/bin/python tools/migrate_items_to_sql.py --env ENV (--dump FILE | --live) [--merge-map FILE]
        [--catalog FILE] [--update-file FILE] [--apply]

It converts every inventory entry, reserved item and magic shop entry of the environment that is still a whole copy
of its item. Entries that already have an item_id stay as they are, so it can run again after a failure.

A copy refers to the first of these that exists:
  1. the catalog item with its name, ignoring capitalization
  2. the catalog item the merge map names for it
  3. the item outside the catalog with its name, which is made if there is none: origin 'dummy' if players only have
     dummy items of that name, and 'player_copy' otherwise
Each entry keeps the rarity and rarity_level it was bought at, because refunds depend on them.

The merge map is a JSON list, or an object with that list as "entries":
    [{"from": <owned name>, "to": <catalog name, or null for its own item>, "variant": <a variant of "to", or null>}]

Without --apply it's a dry run. It works on a scratch database, a copy of the app's own if ENV is the environment this
code is set to and an empty one otherwise, and never writes to Firebase. --catalog imports a catalog into the scratch
database first, in any shape tools/import_items.py takes.

--apply needs --live, the environment this code is set to, a catalog that tools/import_items.py has imported, and
maintenance mode, because a purchase made while it runs would be overwritten.

Either way the update is first tried on a copy of the data in memory, read back through the app's own code and
compared with the original entries. Only if all of them match is it sent, as one update: Firebase changes every path
or none. Then the live data is read back and compared the same way.

Exit status: 0 when every entry reads back right, 1 when one doesn't or can't be converted, 2 on bad input.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from config.environment import Environment, EnvironmentConfig  # noqa: E402
from controller.characters import DUMMY_ITEM_DESCRIPTION  # noqa: E402
from db import database  # noqa: E402
from source import itemtablesource, magicshopsource, playerssource  # noqa: E402
from source.sourcefields import (  # noqa: E402
    ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_ATTUNEMENT, ITEM_FIELD_BANNED, ITEM_FIELD_CONSUMABLE,
    ITEM_FIELD_DESCRIPTION, ITEM_FIELD_ID, ITEM_FIELD_NAME, ITEM_FIELD_OFFICIAL, ITEM_FIELD_PRICE, ITEM_FIELD_RARITY,
    ITEM_FIELD_RARITY_LEVEL, ITEM_FIELD_VARIANTS, INVENTORY_ITEM_FIELD_VARIANT, ITEM_REFERENCE_FIELD_ITEM_ID,
    PLAYER_FIELD_CHARACTERS, PLAYER_FIELD_INVENTORY, PLAYER_FIELD_RESERVED_ITEMS,
)
from tools.import_items import InputError, check_item_table, items_to_import, live_firebase, load_dataset  # noqa: E402
from tools.scratch import FakeRef, scratch_database  # noqa: E402
from util.utils import RARITIES  # noqa: E402

PLAYERS_PATH = "players"
INVENTORIES_PATH = "player_inventories"
MAGIC_SHOP_PATH = "magic_shop_items"

# What an entry takes from its item's row. Everything else a copy holds is its own.
ROW_FIELDS = (
    ITEM_FIELD_NAME, ITEM_FIELD_DESCRIPTION, ITEM_FIELD_PRICE, ITEM_FIELD_ATTUNEMENT, ITEM_FIELD_CONSUMABLE,
    ITEM_FIELD_OFFICIAL, ITEM_FIELD_BANNED, ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_VARIANTS,
)
LONG_FIELDS = (ITEM_FIELD_DESCRIPTION, ITEM_FIELD_VARIANTS)  # too long to print


# ---------------------------------------------------------------- input

def load_json(path: str):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError) as exc:
        raise InputError(f"{path}: {exc}")


def load_merge_map(path: str) -> dict:
    """{casefolded owned name: its entry}"""
    data = load_json(path)
    entries = data.get("entries") if isinstance(data, dict) else data
    try:
        merge_map = {entry["from"].casefold(): entry for entry in entries}
        targets = [entry["to"] for entry in entries]
    except (AttributeError, KeyError, TypeError):
        raise InputError(f"{path}: not a list of objects with \"from\" and \"to\"")
    if len(merge_map) != len(targets):
        raise InputError(f"{path}: names an item twice, ignoring capitalization")
    return merge_map


def read_environment(firebase) -> dict:
    """What holds items in an environment, by path. firebase is a reference to the environment's root."""
    data = {path: firebase.child(path).get() for path in (PLAYERS_PATH, INVENTORIES_PATH, MAGIC_SHOP_PATH)}
    if not data[PLAYERS_PATH]:
        raise InputError("This environment has no players")
    not_moved = [player_id for player_id, player in data[PLAYERS_PATH].items()
                 if PLAYER_FIELD_INVENTORY in player or PLAYER_FIELD_CHARACTERS in player]
    if not_moved:
        raise InputError("These players still hold their inventory or characters inside players/. The app moves them "
                         f"out when it reads them: {', '.join(not_moved)}")
    return data


def item_lists(data: dict):
    """(path, entries, the fields an entry stores itself) for every list of items in read_environment's data."""
    for player_id, inventory in (data[INVENTORIES_PATH] or {}).items():
        yield f"{INVENTORIES_PATH}/{player_id}", without_holes(inventory), playerssource.INVENTORY_ENTRY_FIELDS
    for player_id, player in data[PLAYERS_PATH].items():
        reserved_items = player.get(PLAYER_FIELD_RESERVED_ITEMS)
        yield f"{PLAYERS_PATH}/{player_id}/{PLAYER_FIELD_RESERVED_ITEMS}", without_holes(reserved_items), ()
    yield MAGIC_SHOP_PATH, without_holes(data[MAGIC_SHOP_PATH]), magicshopsource.SHOP_ENTRY_FIELDS


def without_holes(entries: Optional[list]) -> list[dict]:
    return [entry for entry in entries or [] if entry is not None]


def is_whole_copy(entry: dict) -> bool:
    return ITEM_REFERENCE_FIELD_ITEM_ID not in entry


def is_dummy(item: dict) -> bool:
    return item.get(ITEM_FIELD_DESCRIPTION) == DUMMY_ITEM_DESCRIPTION


# ---------------------------------------------------------------- conversion

def find_unresolved(copies: list[dict], merge_map: dict, catalog: dict) -> list[str]:
    """What keeps copies from being matched to a row. catalog is {casefolded name: item}."""
    problems = [f"a copy without a name: {item}" for item in copies if not isinstance(item.get(ITEM_FIELD_NAME), str)]
    for entry in merge_map.values():
        if entry["to"] is None:
            continue
        target = catalog.get(entry["to"].casefold())
        variant = entry.get("variant")
        if target is None:
            problems.append(f"merge map, {entry['from']!r}: the catalog has no {entry['to']!r}")
        elif variant is not None and variant not in target.get(ITEM_FIELD_VARIANTS, []):
            problems.append(f"merge map, {entry['from']!r}: {target[ITEM_FIELD_NAME]!r} has no variant {variant!r}")
    return problems


def refer_to_rows(copies: list[dict], merge_map: dict, catalog: dict):
    """Give every copy the item_id of its row, and the variant the merge map names. Makes the rows that are missing."""
    outside_catalog = []
    for item in copies:
        name = item[ITEM_FIELD_NAME].casefold()
        merge = merge_map.get(name)
        if name in catalog:
            item[ITEM_REFERENCE_FIELD_ITEM_ID] = catalog[name][ITEM_FIELD_ID]
        elif merge is not None and merge["to"] is not None:
            item[ITEM_REFERENCE_FIELD_ITEM_ID] = catalog[merge["to"].casefold()][ITEM_FIELD_ID]
            if merge.get("variant") is not None:
                item[INVENTORY_ITEM_FIELD_VARIANT] = merge["variant"]
        else:
            outside_catalog.append(item)
    # The dummies last: where a player has a real copy of the same name, the new row gets that one's description.
    for origin, items in (
        (itemtablesource.ITEM_ORIGIN_PLAYER_COPY, [item for item in outside_catalog if not is_dummy(item)]),
        (itemtablesource.ITEM_ORIGIN_DUMMY, [item for item in outside_catalog if is_dummy(item)]),
    ):
        for item, item_id in zip(items, itemtablesource.get_or_create_item_ids(items, origin)):
            item[ITEM_REFERENCE_FIELD_ITEM_ID] = item_id


# ---------------------------------------------------------------- verification

def verify(firebase, before: dict, merge_map: dict) -> list[str]:
    """Reads every entry back through the app's code. Returns what differs from before, other than as intended."""
    playerssource.players_ref = firebase.child(PLAYERS_PATH)
    playerssource.player_inventories_ref = firebase.child(INVENTORIES_PATH)
    magicshopsource.shop_ref = firebase.child(MAGIC_SHOP_PATH)
    players = playerssource.get_all_players(include_characters=False)
    after = {path: entries for path, entries, _ in item_lists({
        PLAYERS_PATH: players,
        INVENTORIES_PATH: {player_id: player.get(PLAYER_FIELD_INVENTORY) for player_id, player in players.items()},
        MAGIC_SHOP_PATH: magicshopsource.get_magic_shop_items(),
    })}
    rows = {item[ITEM_FIELD_ID]: item for item in itemtablesource.get_items(in_catalog=None)}
    problems = []
    for path, old_entries, _ in item_lists(before):
        new_entries = after.get(path, [])
        if len(old_entries) != len(new_entries):
            problems.append(f"{path}: {len(old_entries)} entries before, {len(new_entries)} after")
            continue
        for position, (old, new) in enumerate(zip(old_entries, new_entries), 1):
            wrong = wrong_fields(old, new, rows, merge_map)
            if wrong:
                problems.append(f"{path}, entry {position} ({old.get(ITEM_FIELD_NAME, 'a reference')}): "
                                + ", ".join(f"{field} is {new.get(field)!r}" for field in wrong))
    return problems


def wrong_fields(old: dict, new: dict, rows: dict, merge_map: dict) -> list[str]:
    """The fields of an entry that aren't what they should be after the migration.

    The item's data has to be its row's, and everything else what the entry held before. Only the merge map may
    change the name, other than its capitalization, and the variant.
    """
    row = rows.get(new.get(ITEM_REFERENCE_FIELD_ITEM_ID))
    if row is None:
        return [ITEM_REFERENCE_FIELD_ITEM_ID]
    expected = {field: value for field, value in old.items() if field not in ROW_FIELDS}
    expected.update({field: row[field] for field in ROW_FIELDS if field in row})
    if is_whole_copy(old):
        expected[ITEM_REFERENCE_FIELD_ITEM_ID] = row[ITEM_FIELD_ID]
        old_name, new_name = old[ITEM_FIELD_NAME].casefold(), row[ITEM_FIELD_NAME].casefold()
        if old_name != new_name:
            merge = merge_map.get(old_name)
            if merge is None or merge["to"] is None or merge["to"].casefold() != new_name:
                return [ITEM_FIELD_NAME]
            if merge.get("variant") is not None:
                expected[INVENTORY_ITEM_FIELD_VARIANT] = merge["variant"]
    return [field for field in expected.keys() | new.keys() if expected.get(field) != new.get(field)]


# ---------------------------------------------------------------- report

def print_section(title: str, lines: list[str]):
    print(f"\n{title} ({len(lines)})")
    for line in lines:
        print(f"  - {line}")


def counted(counts: Counter) -> list[str]:
    return [f"{text}: {count}" for text, count in sorted(counts.items())]


def print_report(copies: list[dict], ids_before: set[int]):
    """What the migration does to the copies, which have their item_id by now. Every number counts entries."""
    rows = {item[ITEM_FIELD_ID]: item for item in itemtablesource.get_items(in_catalog=None)}
    created, capitalization, merged, rarities, unpriced = Counter(), Counter(), Counter(), Counter(), Counter()
    differences = defaultdict(Counter)
    for item in copies:
        row = rows[item[ITEM_REFERENCE_FIELD_ITEM_ID]]
        name, row_name = item[ITEM_FIELD_NAME], row[ITEM_FIELD_NAME]
        if row[ITEM_FIELD_ID] not in ids_before:
            origin = itemtablesource.ITEM_ORIGIN_DUMMY if is_dummy(row) else itemtablesource.ITEM_ORIGIN_PLAYER_COPY
            created[f"{origin}: {row_name!r}"] += 1
        if name.casefold() != row_name.casefold():
            variant = item.get(INVENTORY_ITEM_FIELD_VARIANT)
            merged[f"{name!r} -> {row_name!r}" + (f", variant {variant!r}" if variant else "")] += 1
        elif name != row_name:
            capitalization[f"{name!r} -> {row_name!r}"] += 1
        paid = f"{item[ITEM_FIELD_RARITY]} {item[ITEM_FIELD_RARITY_LEVEL]}"
        now = f"{row[ITEM_FIELD_RARITY]} {row[ITEM_FIELD_RARITY_LEVEL]}"
        if paid != now:
            rarities[f"{row_name}: bought as {paid}, now {now}"] += 1
        if row[ITEM_FIELD_RARITY] not in RARITIES or not row[ITEM_FIELD_RARITY_LEVEL]:
            unpriced[f"{row_name}: {now}"] += 1
        if is_dummy(item) and not is_dummy(row):
            differences[row_name]["a dummy item"] += 1  # it had none of the item's data, so every field would be listed
            continue
        for field in ROW_FIELDS[1:]:  # the name has its own sections
            if item.get(field) != row.get(field):
                change = "" if field in LONG_FIELDS else f" {item.get(field)!r} -> {row.get(field)!r}"
                differences[row_name][field + change] += 1

    print_section("Items made outside the catalog, by origin", counted(created))
    print_section("Names that change only in capitalization", counted(capitalization))
    print_section("Names that change through the merge map", counted(merged))
    print_section("Bought at another rarity than the item's today. They keep it, and refund at it", counted(rarities))
    print_section("Copies of an item that has no price today. They keep their own", counted(unpriced))
    print_section("Copies that differ from their item, which wins", [
        f"{row_name}: " + ", ".join(f"{change} ({count})" for change, count in sorted(changes.items()))
        for row_name, changes in sorted(differences.items())])


# ---------------------------------------------------------------- main

def migrate(firebase, merge_map: dict, update_file: str, apply: bool) -> int:
    """Convert the environment whose root firebase refers to. The rows go to the app's current database."""
    before = read_environment(firebase)
    catalog = {item[ITEM_FIELD_NAME].casefold(): item for item in itemtablesource.get_items()}
    if not catalog:
        raise InputError("The item table is empty. Import the catalog first, with tools/import_items.py, or for a dry "
                         "run with --catalog")
    to_convert = [(path, entries, own_fields) for path, entries, own_fields in item_lists(copy.deepcopy(before))
                  if any(map(is_whole_copy, entries))]
    copies = [entry for _, entries, _ in to_convert for entry in entries if is_whole_copy(entry)]
    unresolved = find_unresolved(copies, merge_map, catalog)
    if unresolved:
        print_section("Can't be resolved", unresolved)
        print("\nNothing was written. Fix these first.")
        return 1

    ids_before = {item[ITEM_FIELD_ID] for item in itemtablesource.get_items(in_catalog=None)}
    refer_to_rows(copies, merge_map, catalog)
    update = {path: itemtablesource.to_item_references(entries, own_fields) for path, entries, own_fields in to_convert}
    with open(update_file, "w", encoding="utf-8") as file:
        json.dump(update, file, ensure_ascii=False, indent=1)
    print(f"Entries: {sum(len(entries) for _, entries, _ in item_lists(before))}, {len(copies)} of them to convert, "
          f"in {len(update)} lists")
    print(f"Firebase update: {update_file}")
    print_report(copies, ids_before)

    trial = FakeRef(before)
    trial.update(update)
    problems = verify(trial, before, merge_map)
    print_section("Verification, before anything is sent: entries that don't read back right", problems)
    if problems:
        print("\nNothing was sent to Firebase.")
        return 1
    if not apply:
        print("\nDry run: nothing was written. Pass --apply to write it.")
        return 0
    if not update:
        print("\nNothing to convert, so nothing was sent.")
        return 0
    firebase.update(update)
    print(f"\nSent {len(update)} lists to Firebase.")
    problems = verify(firebase, before, merge_map)
    print_section("Verification of the live data: entries that don't read back right", problems)
    return 1 if problems else 0


def scratch_contents(env: str) -> Optional[bytes]:
    """What a dry run's database starts with. Another environment's database isn't on this machine."""
    if env == EnvironmentConfig.CURRENT_ENV.value and os.path.isfile(EnvironmentConfig.get_database_path()):
        return database.backup_bytes()
    return None


def import_into_scratch(catalog: str):
    refused = itemtablesource.import_catalog(items_to_import(load_dataset(catalog, env="prod")), dry_run=False)["refused"]
    if refused:
        raise InputError(f"{catalog}: the item table refuses {len(refused)} items. tools/import_items.py lists them")


def check_can_apply(env: str):
    if env != EnvironmentConfig.CURRENT_ENV.value:
        raise InputError(f"This code is set to {EnvironmentConfig.CURRENT_ENV.value}, so its item ids mean nothing in "
                         f"{env}'s Firebase data")
    if not EnvironmentConfig.is_maintenance_mode():
        raise InputError("Turn maintenance mode on first (MAINTENANCE_MODE=1). What players do while this runs would "
                         "be overwritten")
    check_item_table()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--env", required=True, choices=[environment.value for environment in Environment],
                        help="whose players and magic shop to convert")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dump", metavar="FILE", help="read them from a full Firebase dump (GET /download_all_data)")
    source.add_argument("--live", action="store_true", help="read them from the live Firebase")
    parser.add_argument("--merge-map", metavar="FILE", help="which catalog items the owned names it lacks stand for")
    parser.add_argument("--catalog", metavar="FILE", help="import this catalog first; for dry runs only")
    parser.add_argument("--update-file", metavar="FILE", help="where to write the Firebase update "
                                                              "(default: migrate_items_ENV.json in the temporary folder)")
    parser.add_argument("--apply", action="store_true", help="write the changes; without it nothing is written")
    args = parser.parse_args(argv)
    if args.apply and not args.live:
        parser.error("--apply needs --live: a dump may be older than the live data")
    if args.apply and args.catalog:
        parser.error("--catalog is for dry runs. Before --apply, import the catalog with tools/import_items.py")
    update_file = args.update_file or os.path.join(tempfile.gettempdir(), f"migrate_items_{args.env}.json")

    try:
        merge_map = load_merge_map(args.merge_map) if args.merge_map else {}
        with contextlib.ExitStack() as stack:
            if args.apply:
                check_can_apply(args.env)
                print(f"Database: {EnvironmentConfig.get_database_path()}")
            else:
                contents = scratch_contents(args.env)
                stack.enter_context(scratch_database(contents))
                print(f"Database: a scratch one, {'empty' if contents is None else 'copied from the app'}")
                if args.catalog:
                    import_into_scratch(args.catalog)
            root = stack.enter_context(live_firebase()) if args.live else FakeRef(load_json(args.dump))
            print(f"Firebase: {args.env}, {'live' if args.live else args.dump}")
            # Prod's data is at the root, next to a folder for each of the others.
            firebase = root if args.env == Environment.PROD.value else root.child(args.env)
            return migrate(firebase, merge_map, update_file, args.apply)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
