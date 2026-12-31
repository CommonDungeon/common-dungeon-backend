"""Turn the item copies in Firebase into references to the item table, or put the copies back from a dump.

Run from the repo root with the project venv, or on the Fly machine:

    venv/bin/python tools/migrate_items_to_sql.py --env ENV (--dump FILE | --live) [--merge-map FILE]
        [--catalog FILE] [--update-file FILE] [--apply]
    venv/bin/python tools/migrate_items_to_sql.py --env ENV (--dump FILE | --live) --restore DUMP [--merge-map FILE]
        [--update-file FILE] [--apply]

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

--restore undoes the migration, for a rollback to the code that can't read references. DUMP is the full Firebase dump
taken just before the migration, and a dump that already holds references is refused. Every inventory, every player's
reserved items and the magic shop go back to exactly what they are in DUMP, and nothing else is written:
  - a list that DUMP doesn't have is removed, because it holds references
  - a player who is in DUMP but no longer in Firebase isn't brought back, and neither is their inventory
What happened to these lists since DUMP is lost, while the tokens spent or refunded stay. So the report lists, per
player, the entries that disappear, come back or change quantity, for an admin to correct by hand. It doesn't list
changed holders.

The values come from DUMP alone. Only the report uses the item table, for the names of the entries that disappear,
and --merge-map, the one the migration ran with, to recognize the entries it renamed. Without the item table of ENV,
the report lists every entry of a list as disappearing and coming back. The restore itself is the same.

A restore is a dry run without --apply too, and --apply needs the same as for the migration, except the catalog. The
update is tried on a copy in memory, sent as one and read back in the same way.

Exit status: 0 when everything reads back right, 1 when something doesn't or can't be converted, 2 on bad input.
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
from typing import Callable, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from config.environment import Environment, EnvironmentConfig  # noqa: E402
from controller.characters import DUMMY_ITEM_DESCRIPTION  # noqa: E402
from db import database  # noqa: E402
from source import itemtablesource, magicshopsource, playerssource  # noqa: E402
from source.sourcefields import (  # noqa: E402
    ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_ATTUNEMENT, ITEM_FIELD_BANNED, ITEM_FIELD_CONSUMABLE,
    ITEM_FIELD_DESCRIPTION, ITEM_FIELD_ID, ITEM_FIELD_NAME, ITEM_FIELD_OFFICIAL, ITEM_FIELD_PRICE, ITEM_FIELD_RARITY,
    ITEM_FIELD_RARITY_LEVEL, ITEM_FIELD_VARIANTS, INVENTORY_ITEM_FIELD_QUANTITY, INVENTORY_ITEM_FIELD_SELLABLE,
    INVENTORY_ITEM_FIELD_VARIANT, ITEM_REFERENCE_FIELD_ITEM_ID, PLAYER_FIELD_CHARACTERS, PLAYER_FIELD_INVENTORY,
    PLAYER_FIELD_NAME, PLAYER_FIELD_RESERVED_ITEMS,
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


def environment_root(root, env: str):
    """Prod's data is at the root of Firebase, next to a folder for each of the others."""
    return root if env == Environment.PROD.value else root.child(env)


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


def stored_lists(data: dict) -> dict:
    """{path: its value, holes included, or None if there is none} for the lists item_lists goes through."""
    stored = FakeRef(data)
    return {path: stored.child(path).get() for path, _, _ in item_lists(data)}


def player_id_in(path: str) -> Optional[str]:
    """Whose list is at a path of item_lists. None for the magic shop."""
    return None if path == MAGIC_SHOP_PATH else path.split("/")[1]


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


def item_quantities(entries: list[dict], item_names: dict[int, str], merge_map: dict) -> dict[tuple, tuple[str, int]]:
    """{what the app stacks copies by (characters.stacks_with): (a label, the quantity)}

    A copy that the merge map names counts as the item that the migration turned it into.
    """
    quantities = {}
    for entry in entries:
        item_id = entry.get(ITEM_REFERENCE_FIELD_ITEM_ID)
        name = entry.get(ITEM_FIELD_NAME) or item_names.get(item_id, f"item #{item_id}")
        variant = entry.get(INVENTORY_ITEM_FIELD_VARIANT)
        sellable = entry.get(INVENTORY_ITEM_FIELD_SELLABLE, True)
        rarity = f"{entry.get(ITEM_FIELD_RARITY)} {entry.get(ITEM_FIELD_RARITY_LEVEL)}".casefold()
        label = f"{name} ({rarity}" + (f", variant {variant!r}" if variant else "") \
            + ("" if sellable else ", not sellable") + ")"
        merge = merge_map.get(name.casefold()) if is_whole_copy(entry) else None
        if merge is not None and merge["to"] is not None:
            name, variant = merge["to"], merge.get("variant") or variant
        item = (name.casefold(), variant, sellable, rarity)
        label, quantity = quantities.get(item, (label, 0))
        quantities[item] = label, quantity + entry.get(INVENTORY_ITEM_FIELD_QUANTITY, 1)  # reserved items have none
    return quantities


def lost_changes(live: dict, dumped: dict) -> list[str]:
    """What changes when a list goes back from live to dumped, both from item_quantities."""
    return [
        *(f"disappears: {label}, quantity {quantity}" for item, (label, quantity) in live.items()
          if item not in dumped),
        *(f"comes back: {label}, quantity {quantity}" for item, (label, quantity) in dumped.items()
          if item not in live),
        *(f"quantity {live[item][1]} -> {quantity}: {label}" for item, (label, quantity) in dumped.items()
          if item in live and live[item][1] != quantity),
    ]


def print_restore_report(before: dict, dumped: dict, gone: set[str], update: dict, item_names: dict[int, str],
                         merge_map: dict):
    """What the restore undoes, other than the format of the entries."""
    players = {**dumped[PLAYERS_PATH], **before[PLAYERS_PATH]}
    entries_before = {path: entries for path, entries, _ in item_lists(before)}
    entries_dumped = {path: entries for path, entries, _ in item_lists(dumped)}

    def label(player_id: str) -> str:
        return f"{players.get(player_id, {}).get(PLAYER_FIELD_NAME)} ({player_id})"

    print_section("Players in the dump who are no longer in Firebase. Neither they nor their items come back", [
        f"{label(player_id)}: {len(entries_dumped.get(f'{INVENTORIES_PATH}/{player_id}', []))} inventory entries, "
        f"{len(entries_dumped[f'{PLAYERS_PATH}/{player_id}/{PLAYER_FIELD_RESERVED_ITEMS}'])} reserved items"
        for player_id in sorted(gone)])

    changes = defaultdict(list)
    for path, entries in update.items():
        lines = lost_changes(item_quantities(entries_before.get(path, []), item_names, merge_map),
                             item_quantities(without_holes(entries), item_names, merge_map))
        if path == MAGIC_SHOP_PATH:
            print(f"\nThe magic shop goes back to the dump's {len(without_holes(entries))} items, which "
                  f"{'differ from' if lines else 'are the same as'} the ones it has now.")
        elif lines:
            kind = "reserved item " if path.startswith(f"{PLAYERS_PATH}/") else ""
            changes[player_id_in(path)] += [kind + line for line in lines]
    print(f"\nPlayers whose items changed since the dump: {len(changes)}")
    if changes:
        print("These changes are lost, while the tokens spent or refunded stay. Correct them by hand.")
    for player_id, lines in changes.items():
        print_section(label(player_id), lines)


# ---------------------------------------------------------------- writing

def write_update_file(update: dict, update_file: str):
    with open(update_file, "w", encoding="utf-8") as file:
        json.dump(update, file, ensure_ascii=False, indent=1)
    print(f"Firebase update: {update_file}")


def try_and_send(firebase, before: dict, update: dict, find_problems: Callable[[object], list[str]],
                 apply: bool) -> int:
    """Try the update on a copy of before, and with apply send it. find_problems reads the result back from a reference
    to the environment's root. Returns the exit status.
    """
    trial = FakeRef()
    trial.set(before)  # drops the paths that hold nothing, as Firebase does
    trial.update(update)
    problems = find_problems(trial)
    print_section("Verification, before anything is sent: what doesn't read back right", problems)
    if problems:
        print("\nNothing was sent to Firebase.")
        return 1
    if not apply:
        print("\nDry run: nothing was written. Pass --apply to write it.")
        return 0
    if not update:
        print("\nThere is nothing to change, so nothing was sent.")
        return 0
    firebase.update(update)
    print(f"\nSent {len(update)} lists to Firebase.")
    problems = find_problems(firebase)
    print_section("Verification of the live data: what doesn't read back right", problems)
    return 1 if problems else 0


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
    print(f"Entries: {sum(len(entries) for _, entries, _ in item_lists(before))}, {len(copies)} of them to convert, "
          f"in {len(update)} lists")
    write_update_file(update, update_file)
    print_report(copies, ids_before)
    return try_and_send(firebase, before, update, lambda ref: verify(ref, before, merge_map), apply)


def restore(firebase, dump, item_names: dict[int, str], merge_map: dict, update_file: str, apply: bool) -> int:
    """Put the lists of items back as they are in dump, a reference to the same environment's root in a Firebase dump.

    item_names, {item_id: name}, and merge_map are only for the report.
    """
    before = read_environment(firebase)
    try:
        dumped = read_environment(dump)
    except InputError as exc:
        raise InputError(f"The dump to restore from: {exc}")
    migrated = [path for path, entries, _ in item_lists(dumped) if not all(map(is_whole_copy, entries))]
    if migrated:
        raise InputError("The dump to restore from already holds references to items, so it was taken after the "
                         f"migration: {', '.join(migrated)}")

    # Reserved items alone would bring these players back without a name or tokens, and the old code can't load that.
    gone = dumped[PLAYERS_PATH].keys() - before[PLAYERS_PATH].keys()
    lists_before = stored_lists(before)
    lists_dumped = {path: value for path, value in stored_lists(dumped).items() if player_id_in(path) not in gone}
    # None, which removes a path from Firebase, for the lists the dump doesn't have.
    lists_after = {path: lists_dumped.get(path) for path in {**lists_before, **lists_dumped}}
    update = {path: value for path, value in lists_after.items() if value != lists_before.get(path)}
    print(f"Lists to change: {len(update)}, {sum(value is None for value in update.values())} of them to remove")
    write_update_file(update, update_file)
    print_restore_report(before, dumped, gone, update, item_names, merge_map)

    def find_problems(ref) -> list[str]:
        found = stored_lists(read_environment(ref))
        return [path for path in {**lists_after, **found} if found.get(path) != lists_after.get(path)]

    return try_and_send(firebase, before, update, find_problems, apply)


def scratch_contents(env: str) -> Optional[bytes]:
    """What a dry run's database starts with. Another environment's database isn't on this machine."""
    if env == EnvironmentConfig.CURRENT_ENV.value and os.path.isfile(EnvironmentConfig.get_database_path()):
        return database.backup_bytes()
    return None


def import_into_scratch(catalog: str):
    refused = itemtablesource.import_catalog(items_to_import(load_dataset(catalog, env="prod")), dry_run=False)["refused"]
    if refused:
        raise InputError(f"{catalog}: the item table refuses {len(refused)} items. tools/import_items.py lists them")


def read_item_names(env: str) -> dict[int, str]:
    """{item_id: name} for the report of a restore, or nothing if the item table of env can't be read here."""
    try:
        if env != EnvironmentConfig.CURRENT_ENV.value:
            raise InputError(f"This code is set to {EnvironmentConfig.CURRENT_ENV.value}")
        check_item_table()
        return {item[ITEM_FIELD_ID]: item[ITEM_FIELD_NAME] for item in itemtablesource.get_items(in_catalog=None)}
    except (InputError, SQLAlchemyError) as exc:
        print(f"No item table for {env}, so the report shows item ids instead of names, and can't tell which entries "
              f"are in both lists: {exc}")
        return {}


def check_can_apply(env: str):
    if env != EnvironmentConfig.CURRENT_ENV.value:
        raise InputError(f"This code is set to {EnvironmentConfig.CURRENT_ENV.value}, so its item ids and its "
                         f"maintenance mode say nothing about {env}")
    if not EnvironmentConfig.is_maintenance_mode():
        raise InputError("Turn maintenance mode on first (MAINTENANCE_MODE=1). What players do while this runs would "
                         "be overwritten")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--env", required=True, choices=[environment.value for environment in Environment],
                        help="whose players and magic shop to convert or restore")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dump", metavar="FILE", help="read them from a full Firebase dump (GET /download_all_data)")
    source.add_argument("--live", action="store_true", help="read them from the live Firebase")
    parser.add_argument("--restore", metavar="DUMP", help="don't convert them, but put them back as they are in this "
                                                          "full Firebase dump, taken just before the migration")
    parser.add_argument("--merge-map", metavar="FILE", help="which catalog items the owned names it lacks stand for")
    parser.add_argument("--catalog", metavar="FILE", help="import this catalog first; for dry runs only")
    parser.add_argument("--update-file", metavar="FILE", help="where to write the Firebase update (default: "
                                                              "migrate_items_ENV.json or restore_items_ENV.json in "
                                                              "the temporary folder)")
    parser.add_argument("--apply", action="store_true", help="write the changes; without it nothing is written")
    args = parser.parse_args(argv)
    if args.apply and not args.live:
        parser.error("--apply needs --live: a dump may be older than the live data")
    if args.restore and args.catalog:
        parser.error("--catalog is for the migration. A restore doesn't need the item table")
    if args.apply and args.catalog:
        parser.error("--catalog is for dry runs. Before --apply, import the catalog with tools/import_items.py")
    update_file = args.update_file or os.path.join(
        tempfile.gettempdir(), f"{'restore' if args.restore else 'migrate'}_items_{args.env}.json")

    try:
        merge_map = load_merge_map(args.merge_map) if args.merge_map else {}
        with contextlib.ExitStack() as stack:
            if args.apply:
                check_can_apply(args.env)
            if args.restore:
                item_names = read_item_names(args.env)
            elif args.apply:
                check_item_table()
                print(f"Database: {EnvironmentConfig.get_database_path()}")
            else:
                contents = scratch_contents(args.env)
                stack.enter_context(scratch_database(contents))
                print(f"Database: a scratch one, {'empty' if contents is None else 'copied from the app'}")
                if args.catalog:
                    import_into_scratch(args.catalog)
            root = stack.enter_context(live_firebase()) if args.live else FakeRef(load_json(args.dump))
            print(f"Firebase: {args.env}, {'live' if args.live else args.dump}")
            firebase = environment_root(root, args.env)
            if args.restore:
                print(f"Restoring from: {args.restore}")
                dump = environment_root(FakeRef(load_json(args.restore)), args.env)
                return restore(firebase, dump, item_names, merge_map, update_file, args.apply)
            return migrate(firebase, merge_map, update_file, args.apply)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
