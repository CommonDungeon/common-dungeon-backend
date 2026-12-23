"""Check a replacement magic item catalog before tools/import_items.py imports it.

Run from the repo root with the project venv:

    venv/bin/python tools/check_items_json.py NEW [--old OLD] [--env prod|test]

NEW is the new catalog and OLD the current data, each in any of the shapes tools/import_items.py takes: a
catalog JSON, a Firebase export or full dump, a 5etools item file, `firebase` for the live all_items2
(read-only; needs `.env` and `serviceAccountKey.json`), or `sqlite:<path>` for the item table of a database
file (read-only). A full dump or `firebase` as OLD also brings player inventories, reserved items and the
current magic shop, which are cross-checked as well. `all_items2` is read from the root for both
environments; `--env` only picks whose players and magic shop to look at.

The new catalog is checked against the shop rules in provider/itemsprovider.py: the static shop sells the
items that are always_available and not banned, the random magic shop draws from every other item that isn't
banned, and banned items are in neither. rarity_level (minor or major) doesn't pick the shop; it only sets
the token price. So an item that isn't banned needs one of the 5 rarities and minor or major, while a banned
item may have any rarity and an empty rarity_level. Every common that isn't banned is always_available, minor
or major, so commons are in the static shop and never in the random shop (plan Q12). Every minor item starts
out always_available (Q15).
'artifact' is a valid rarity, but has no token price, so only banned items may have it (Q13).
A Firebase OLD is read with the shop rules it was made for (minor or always_available: static shop; major:
random shop), so the comparison shows what moves between the shops. A `sqlite:` OLD is read with the new ones.

Three groups of checks:
  1. Format: every item has the fields and types the code reads, and its name is there and unique.
  2. Dry run: the catalog is imported into a scratch SQLite database and goes through the app's own code: the
     item lists, the static shop, magic shop generation and the item messages. An in-memory stand-in for
     Firebase holds the generated magic shop.
  3. Comparison with OLD: removed, added and renamed items, changed fields, hand-curated data that
     would be lost, what moves between the shops, and items players hold that would leave the catalog.

Exit status: 0 when nothing would break (warnings allowed), 1 when there are errors, 2 on bad input.
Nothing is written to Firebase or to the app's database.
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools import scratch  # noqa: E402

scratch.use_scratch_database()  # before the imports below, which connect the app to its database

from controller import magicshop, staticshop  # noqa: E402
from provider import itemsprovider, magicshopprovider  # noqa: E402
from source import itemssource, itemtablesource, magicshopsource  # noqa: E402
from source.sourcefields import (  # noqa: E402
    ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_ATTUNEMENT, ITEM_FIELD_BANNED, ITEM_FIELD_CONSUMABLE,
    ITEM_FIELD_DESCRIPTION, ITEM_FIELD_NAME, ITEM_FIELD_OFFICIAL, ITEM_FIELD_PRICE, ITEM_FIELD_RARITY,
    ITEM_FIELD_RARITY_LEVEL, ITEM_FIELD_VARIANTS,
)
from tools.import_items import PLUS_4, SQLITE_PREFIX, Dataset, InputError, index_by_name, load_dataset  # noqa: E402
from util import itemutils, utils  # noqa: E402
from util.utils import ARTIFACT, RARITIES, RARITY_LEVELS  # noqa: E402

ERROR, WARN, NOTE = "ERROR", "WARN", "NOTE"
LEVEL_ORDER = {ERROR: 0, WARN: 1, NOTE: 2}
DETAIL_LIMIT = 15

STRING_FIELDS = (ITEM_FIELD_NAME, ITEM_FIELD_DESCRIPTION, ITEM_FIELD_PRICE, ITEM_FIELD_RARITY, ITEM_FIELD_RARITY_LEVEL)
REQUIRED_FIELDS = (ITEM_FIELD_NAME, ITEM_FIELD_DESCRIPTION, ITEM_FIELD_PRICE, ITEM_FIELD_RARITY, ITEM_FIELD_ATTUNEMENT)
OPTIONAL_BOOL_FIELDS = (ITEM_FIELD_CONSUMABLE, ITEM_FIELD_OFFICIAL, ITEM_FIELD_BANNED, ITEM_FIELD_ALWAYS_AVAILABLE)
KNOWN_FIELDS = set(REQUIRED_FIELDS) | set(STRING_FIELDS) | set(OPTIONAL_BOOL_FIELDS) | {ITEM_FIELD_VARIANTS}

# Highest character level of each tier, i.e. what makes generate_random_shop_list draw that rarity.
SHOP_LEVEL_FOR_RARITY = {utils.UNCOMMON: 4, utils.RARE: 9, utils.VERY_RARE: 14, utils.LEGENDARY: 20}
SHOP_SIZE = magicshop.SHOP_MAX_NUMBER_OF_ITEMS
SHOP_MAX_PARTY = SHOP_SIZE - 1  # generate_random_shop_list refuses 20 or more character levels
SHOP_TYPICAL_PARTY = 6
GLUED_SENTENCES = re.compile(r"[a-z][.!?][A-Z]")  # "an action.If the bag": no description in the 2026-10 catalog has it


# ---------------------------------------------------------------- shop rules

def is_true(item: dict, field_name: str) -> bool:
    return item.get(field_name) is True


def in_static_shop(item: dict) -> bool:
    """itemsprovider.get_static_shop_items, for a catalog that isn't in the item table."""
    return is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE) and not is_true(item, ITEM_FIELD_BANNED)


def in_random_pool(item: dict) -> bool:
    """itemsprovider.get_random_shop_pool, for a catalog that isn't in the item table."""
    return not is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE) and not is_true(item, ITEM_FIELD_BANNED)


def old_in_static_shop(item: dict) -> bool:
    """The rule Firebase's all_items2 was made for: it doesn't check 'banned'."""
    return item.get(ITEM_FIELD_RARITY_LEVEL) == utils.TYPE_MINOR or is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE)


def old_in_random_pool(item: dict) -> bool:
    """The rule Firebase's all_items2 was made for: the shop also skipped legendaries named '+4'."""
    rarity = item.get(ITEM_FIELD_RARITY)
    skipped = isinstance(rarity, str) and rarity.casefold() == utils.LEGENDARY \
        and PLUS_4.search(item.get(ITEM_FIELD_NAME, ""))
    return item.get(ITEM_FIELD_RARITY_LEVEL) == utils.TYPE_MAJOR and in_random_pool(item) and not skipped


def drawable(item: dict) -> bool:
    """Whether generate_random_shop_list can draw an item of its pool: it never draws commons (plan Q12), and an item
    that can't be priced breaks it."""
    return priceable(item) and not is_common(item)


def is_common(item: dict) -> bool:
    rarity = item.get(ITEM_FIELD_RARITY)
    return isinstance(rarity, str) and rarity.casefold() == utils.COMMON


def priceable(item: dict) -> bool:
    """Whether the code can turn the item into an Item and price it (rarity_strings_to_rarity)."""
    rarity, rarity_level = item.get(ITEM_FIELD_RARITY), item.get(ITEM_FIELD_RARITY_LEVEL)
    return isinstance(rarity, str) and rarity.casefold() in RARITIES \
        and isinstance(rarity_level, str) and rarity_level.casefold() in RARITY_LEVELS


# ---------------------------------------------------------------- report

@dataclass
class Finding:
    level: str
    message: str
    details: list[str] = field(default_factory=list)


class Report:
    def __init__(self, full: bool):
        self.full = full
        self.sections: list[tuple[str, list[Finding]]] = []

    def section(self, title: str):
        self.sections.append((title, []))

    def add(self, level: str, message: str, details=()):
        self.sections[-1][1].append(Finding(level, message, list(details)))

    def count(self, level: str) -> int:
        return sum(1 for _, findings in self.sections for f in findings if f.level == level)

    def print(self):
        for title, findings in self.sections:
            print(f"\n== {title}")
            if not findings:
                print("  ok")
            for finding in sorted(findings, key=lambda f: LEVEL_ORDER[f.level]):
                print(f"  {finding.level:<5}  {finding.message}")
                shown = finding.details if self.full else finding.details[:DETAIL_LIMIT]
                for detail in shown:
                    print(f"         - {detail}")
                if len(finding.details) > len(shown):
                    print(f"         ... and {len(finding.details) - len(shown)} more (--full lists them all)")
        errors, warnings, notes = self.count(ERROR), self.count(WARN), self.count(NOTE)
        print(f"\n== Result: {errors} errors, {warnings} warnings, {notes} notes")
        if errors:
            print("Not safe to replace: the errors above would break the app or lose items.")
        else:
            print("Nothing above would break the app. Read the warnings: they are data that would change or be lost.")


class Issues:
    """Groups per-item findings under one message each, in first-seen order."""

    def __init__(self):
        self.by_message: dict[tuple[str, str], list[str]] = {}

    def add(self, level: str, message: str, detail: str):
        self.by_message.setdefault((level, message), []).append(detail)

    def flush(self, report: Report):
        for (level, message), details in self.by_message.items():
            report.add(level, f"{message} ({len(details)})", details)


# ---------------------------------------------------------------- 1. format

def check_format(dataset: Dataset, report: Report) -> tuple[dict, set]:
    """Returns the catalog as it would be stored ({name: item}) and the names of the items that have errors."""
    issues = Issues()
    bad: set[str] = set()
    versions_by_name: dict[str, list] = defaultdict(list)
    by_casefold: dict[str, set] = defaultdict(set)
    unknown_fields: dict[str, list] = defaultdict(list)

    for note in dataset.notes:
        report.add(WARN, note)
    if dataset.conversion_errors:
        report.add(ERROR, "The 5etools conversion (itemssource.append_new_item) crashes on these entries, "
                          "so init_in_firebase would stop before writing anything", dataset.conversion_errors)

    for position, (key, item) in enumerate(dataset.entries):
        where = f"key {key!r}" if key is not None else f"entry #{position}"
        if not isinstance(item, dict):
            issues.add(ERROR, "Entries that aren't objects", f"{where}: {type(item).__name__}")
            continue
        name = item.get(ITEM_FIELD_NAME)
        if not isinstance(name, str) or not name.strip():
            issues.add(ERROR, "Items without a usable name (items are matched and bought by name)",
                       f"{where}: name = {name!r}")
            continue

        errors_before = sum(len(v) for (lvl, _), v in issues.by_message.items() if lvl == ERROR)
        versions_by_name[name].append(item)
        by_casefold[name.casefold()].add(name)

        if any(ord(c) < 32 or ord(c) == 127 for c in name):
            issues.add(ERROR, "Names with a control character (newline, tab, ...)", repr(name))
        if key is not None and key != name:
            issues.add(WARN, "JSON key differs from the item's name; the item would be stored under its name",
                       f"key {key!r}, name {name!r}")
        if name != name.strip() or "  " in name:
            issues.add(WARN, "Stray or doubled spaces in the name", repr(name))

        for field_name in REQUIRED_FIELDS:
            if item.get(field_name) is None:
                issues.add(ERROR, f"Missing '{field_name}': the item table refuses the item without it", name)
        for field_name in STRING_FIELDS:
            value = item.get(field_name)
            if value is not None and not isinstance(value, str):
                issues.add(ERROR, f"'{field_name}' must be a string", f"{name}: {value!r}")
        attunement = item.get(ITEM_FIELD_ATTUNEMENT)
        if attunement is not None and not isinstance(attunement, bool):
            issues.add(ERROR, "'attunement' must be true or false", f"{name}: {attunement!r}")
        for field_name in OPTIONAL_BOOL_FIELDS:
            value = item.get(field_name)
            if value is not None and not isinstance(value, bool):
                issues.add(ERROR, f"'{field_name}' must be true or false", f"{name}: {value!r}")

        banned = is_true(item, ITEM_FIELD_BANNED)
        rarity = item.get(ITEM_FIELD_RARITY)
        if isinstance(rarity, str):
            if rarity.casefold() == ARTIFACT:
                if not banned:
                    issues.add(ERROR, "Artifacts that aren't banned: artifacts have no token price yet (plan Q13), "
                                      "so no shop can sell them", name)
            elif rarity.casefold() not in RARITIES:
                if banned:
                    issues.add(NOTE, f"Banned items with a rarity outside the 5 and '{ARTIFACT}': allowed while "
                                     "banned, since no shop gets them; unbanning one needs a real rarity",
                               f"{name}: {rarity!r}")
                else:
                    issues.add(ERROR, f"Items that aren't banned need one of the 5 rarities "
                                      f"({', '.join(RARITIES)}): the shops can't price or draw them",
                               f"{name}: {rarity!r}")
            elif rarity not in RARITIES:
                issues.add(NOTE, "Rarity isn't lowercase: the importer lowercases it", f"{name}: {rarity!r}")
        rarity_level = item.get(ITEM_FIELD_RARITY_LEVEL)
        if rarity_level is None:
            rarity_level = ""  # the importer stores both as null
        if isinstance(rarity_level, str) and rarity_level not in RARITY_LEVELS:
            if rarity_level.casefold() in RARITY_LEVELS:
                issues.add(NOTE, "rarity_level isn't lowercase: the importer lowercases it", f"{name}: {rarity_level!r}")
            elif banned:
                issues.add(NOTE, "Banned items without 'minor' or 'major': allowed while banned; unbanning one "
                                 "needs it", f"{name}: {rarity_level!r}")
            else:
                issues.add(ERROR, "Items that aren't banned need rarity_level 'minor' or 'major': it sets the token "
                                  "price, and the code can't load the item without it", f"{name}: {rarity_level!r}")

        variants = item.get(ITEM_FIELD_VARIANTS)
        if variants is not None and (not isinstance(variants, list)
                                     or any(not isinstance(v, str) or not v.strip() for v in variants)):
            issues.add(ERROR, "'variants' must be a list of non-empty strings", f"{name}: {variants!r}")

        for field_name in item:
            if field_name not in KNOWN_FIELDS:
                unknown_fields[field_name].append(name)

        description = item.get(ITEM_FIELD_DESCRIPTION)
        if isinstance(description, str):
            if not description.strip() or description.strip() == "*missing description*":
                issues.add(WARN, "Empty or placeholder description", name)
            elif "{@" in description:
                issues.add(WARN, "Unconverted 5etools tags in the description, e.g. {@spell fireball}", name)
            glued = GLUED_SENTENCES.search(description)
            if glued:
                issues.add(WARN, "Sentences run together, so a paragraph break was probably lost (the current "
                                 "catalog separates paragraphs with a newline)",
                           f"{name}: ...{description[max(glued.start() - 25, 0):glued.end() + 15]}...")

        if banned and is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE):
            issues.add(WARN, "Banned and always_available: banned wins, so it's in neither shop", name)
        if not banned and is_common(item) and not is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE):
            issues.add(ERROR, "Commons that aren't banned must be always_available, minor or major: every common is "
                              "in the static shop and never in the random shop (plan Q12), and the item table "
                              "refuses them otherwise", name)
        elif not banned and rarity_level == utils.TYPE_MINOR and not is_true(item, ITEM_FIELD_ALWAYS_AVAILABLE):
            issues.add(WARN, "Minor but not always_available: the first catalog puts every minor item in the static "
                             "shop (plan Q15)", name)

        errors_after = sum(len(v) for (lvl, _), v in issues.by_message.items() if lvl == ERROR)
        if errors_after > errors_before:
            bad.add(name)

    for name in sorted(n for n, versions in versions_by_name.items() if len(versions) > 1):
        versions = versions_by_name[name]
        detail = f"{name} ({len(versions)}x)"
        if dataset.converted:
            issues.add(WARN, "Same name more than once with different data (5etools lists some items in several "
                             "books); the last one is imported", detail)
        else:
            issues.add(ERROR, "Same name more than once: the importer refuses them", detail)
    for names in by_casefold.values():
        if len(names) > 1:
            issues.add(ERROR, "Names that differ only in capitalization: the importer refuses them",
                       " / ".join(sorted(names)))
    issues.flush(report)
    for field_name, names in sorted(unknown_fields.items()):
        report.add(WARN, f"Unknown field '{field_name}' on {len(names)} items: the importer drops it", names)

    catalog = index_by_name(dataset.entries)
    if not catalog:
        report.add(ERROR, "No items found")
    else:
        size_kb = len(json.dumps(catalog, ensure_ascii=False).encode("utf-8")) / 1024
        report.add(NOTE, f"{len(catalog)} items, {size_kb:.0f} KB of JSON")
    return catalog, bad


# ---------------------------------------------------------------- 2. dry run

def short_exception(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


def dry_run(catalog: dict, bad: set, report: Report, shop_runs: int):
    items = {name: item for name, item in catalog.items() if name not in bad}
    if bad:
        report.add(NOTE, f"The {len(bad)} items with format errors are left out of the dry run")
    if not items:
        report.add(ERROR, "Nothing left to dry-run")
        return

    refused = itemtablesource.import_catalog(list(items.values()), dry_run=False)["refused"]
    if refused:
        report.add(ERROR, f"The item table refuses these items, so nothing can be imported ({len(refused)})",
                   [f"{name}: {reason}" for name, reason in refused])
        return
    magicshopsource.shop_ref = scratch.FakeRef()
    magicshopsource.last_shop_date = scratch.FakeRef()
    random.seed(20261112)

    issues = Issues()
    counts = {}
    for label, read in (("all items (GET /get_all_items)", itemtablesource.get_items),
                        ("static shop: always_available, not banned", itemsprovider.get_static_shop_items),
                        ("random shop pool: not always_available, not banned",
                         lambda: itemsprovider.get_random_shop_pool(RARITIES)),
                        ("banned: in neither shop", lambda: itemtablesource.get_items(banned=True))):
        try:
            counts[label] = len(read())
        except Exception as exc:
            issues.add(ERROR, "Item lists that fail", f"{label}: {short_exception(exc)}")
    if counts:
        report.add(NOTE, "Items per list", [f"{label}: {n}" for label, n in counts.items()])

    for data in itemtablesource.get_items():
        name = data[ITEM_FIELD_NAME]
        if is_true(data, ITEM_FIELD_BANNED) and not priceable(data):
            continue  # reported in the format section; no shop gets it
        try:
            item = itemsprovider.map_item_data_to_item(data)
            itemutils.get_item_info_message(item)
            itemutils.get_shop_item_description(item)
            itemutils.get_homebrew_item_confirmation_description(item)
            itemutils.get_reserved_item_message(item)
            itemutils.get_static_shop_message(item)
        except Exception as exc:
            issues.add(ERROR, "Items the backend can't load or describe", f"{name}: {short_exception(exc)}")

    try:
        static_shop = itemsprovider.get_static_shop_items()
    except Exception as exc:
        issues.add(ERROR, "The static shop doesn't load", short_exception(exc))
        static_shop = []
    for data in static_shop:
        name = data.get(ITEM_FIELD_NAME)
        try:
            # GET /static_shop_items
            utils.tokens_per_rarity_number(rarity=data[ITEM_FIELD_RARITY], rarity_level=data[ITEM_FIELD_RARITY_LEVEL])
            # POST /buy_static_shop_item, up to the point where it touches the player
            item = itemsprovider.get_static_shop_item_by_name(name)
            if item is None:
                raise LookupError("get_static_shop_item_by_name doesn't find it")
            staticshop.item_to_shop_item(item, variant=(item.variants or [None])[0])
        except Exception as exc:
            issues.add(ERROR, "Static shop items that can't be priced or bought", f"{name}: {short_exception(exc)}")

    check_magic_shop(issues, report, shop_runs)
    issues.flush(report)


def check_magic_shop(issues: Issues, report: Report, shop_runs: int):
    drawable: Counter = Counter()
    try:
        pool = itemsprovider.get_random_shop_pool(RARITIES)
    except Exception as exc:
        issues.add(ERROR, "The magic shop can't load its pool", short_exception(exc))
        return
    for item in pool:
        drawable[item.rarity.rarity] += 1
    report.add(NOTE, "Items the random magic shop can draw (its pool); a shop has "
                     f"{SHOP_SIZE} items and each character needs one of their tier. Commons are never drawn",
               [f"{rarity}: {drawable[rarity]}" for rarity in RARITIES if rarity != utils.COMMON])
    plus_4 = [item.name for item in pool if PLUS_4.search(item.name)]
    if plus_4:
        report.add(WARN, "Items named '+4' that aren't banned: the random shop used to skip the legendary ones and "
                         f"doesn't any more, so ban them ({len(plus_4)})", plus_4)

    scenarios = [(f"{party} characters at level {level}", ",".join([str(level)] * party), party, rarity)
                 for rarity, level in SHOP_LEVEL_FOR_RARITY.items()
                 for party in (SHOP_TYPICAL_PARTY, SHOP_MAX_PARTY)]
    scenarios.append(("characters at levels 2, 6, 11, 16", "2,6,11,16", 4, None))
    for label, levels_csv, party, rarity in scenarios:
        failures: Counter = Counter()
        for _ in range(shop_runs):
            try:
                magicshop.generate_new_magic_shop(levels_csv)
                shop = magicshopprovider.get_magic_shop_items()
                names = [item.name for item in shop]
                if len(shop) != SHOP_SIZE or len(set(names)) != len(names):
                    raise AssertionError(f"{len(shop)} items, {len(set(names))} distinct")
                magicshop.get_current_shop_string()
                for item in shop:
                    magicshop.get_shop_item_description(item.index)
            except Exception as exc:
                failures[short_exception(exc)] += 1
        if not failures:
            continue
        reason, _ = failures.most_common(1)[0]
        detail = f"{label}: failed {sum(failures.values())} of {shop_runs} runs ({reason})"
        if rarity:
            detail += f"; it needs {party} drawable {rarity} items and has {drawable[rarity]}"
        if party == SHOP_MAX_PARTY:
            issues.add(WARN, f"Magic shop generation fails for the largest party it allows ({SHOP_MAX_PARTY})", detail)
        else:
            issues.add(ERROR, "Magic shop generation fails", detail)


# ---------------------------------------------------------------- 3. comparison

def effective(item: dict, field_name: str):
    """The field's value as the importer stores it, however the catalog writes it."""
    value = item.get(field_name)
    if field_name in OPTIONAL_BOOL_FIELDS:
        return False if value is None else value
    if field_name in (ITEM_FIELD_RARITY, ITEM_FIELD_RARITY_LEVEL) and isinstance(value, str):
        value = value.casefold()
    if field_name in (ITEM_FIELD_RARITY_LEVEL, ITEM_FIELD_VARIANTS):
        return value or None
    return value


def token_price(item: dict) -> str:
    try:
        return utils.tokens_per_rarity(item[ITEM_FIELD_RARITY], item[ITEM_FIELD_RARITY_LEVEL]) or "?"
    except Exception:
        return "?"


def find_renames(old: dict, new: dict, removed: list[str], added: list[str]) -> dict[str, str]:
    """Pairs a removed name with an added one: the same name in other capitals, or else the closest name of the
    same rarity (without that, 'Battleaxe +4' would pair with the mundane 'Battleaxe')."""
    unmatched = set(added)
    by_casefold = {name.casefold(): name for name in added}
    renames = {}
    for name in removed:
        match = by_casefold.get(name.casefold())
        if match not in unmatched:
            rarity = effective(old[name], ITEM_FIELD_RARITY)
            candidates = sorted(n for n in unmatched if effective(new[n], ITEM_FIELD_RARITY) == rarity)
            close = difflib.get_close_matches(name, candidates, n=1, cutoff=0.85)
            match = close[0] if close else None
        if match:
            renames[name] = match
            unmatched.discard(match)
    return renames


def compare(old: dict, new: dict, usage: Optional[dict], report: Report, old_static, old_pool):
    """old_static and old_pool are the shop rules OLD was made for."""
    removed = sorted(set(old) - set(new))
    added = sorted(set(new) - set(old))
    renames = find_renames(old, new, removed, added)
    gone = [name for name in removed if name not in renames]
    really_added = sorted(set(added) - set(renames.values()))
    pairs = [(name, name) for name in sorted(set(old) & set(new))] + sorted(renames.items())

    report.add(NOTE, f"Old {len(old)} items, new {len(new)}: {len(set(old) & set(new))} kept, "
                     f"{len(renames)} probably renamed, {len(gone)} removed, {len(really_added)} added")
    old_groups = Counter((effective(i, ITEM_FIELD_RARITY), effective(i, ITEM_FIELD_RARITY_LEVEL)) for i in old.values())
    new_groups = Counter((effective(i, ITEM_FIELD_RARITY), effective(i, ITEM_FIELD_RARITY_LEVEL)) for i in new.values())
    groups = sorted(set(old_groups) | set(new_groups),
                    key=lambda g: (RARITIES.index(g[0]) if g[0] in RARITIES else 99, str(g[1])))
    report.add(NOTE, "Items per rarity, old -> new",
               [f"{r}/{l}: {old_groups[(r, l)]} -> {new_groups[(r, l)]}" for r, l in groups])

    if renames:
        report.add(WARN, "Probably renamed (removed name -> closest new name). Check each one: players' "
                         "copies keep the old name, and new purchases won't stack with them",
                   [f"{a} -> {b}" for a, b in sorted(renames.items())])
    if gone:
        report.add(WARN, "Removed: in the current catalog, not in the new one", gone)
    if really_added:
        report.add(NOTE, "Added", really_added)

    curated = (
        ("Removed items that today's static shop sells", old_static),
        ("Removed homebrew items (official: false)", lambda i: i.get(ITEM_FIELD_OFFICIAL) is False),
        ("Removed items with variants", lambda i: bool(i.get(ITEM_FIELD_VARIANTS))),
    )
    for message, matches in curated:
        names = [name for name in gone if matches(old[name])]
        if names:
            report.add(WARN, message, names)
    hand_added = {item[ITEM_FIELD_NAME] for item in itemssource.manually_inserted_items()}
    names = [name for name in gone if name in hand_added]
    if names:
        report.add(WARN, "Removed items that itemssource.manually_inserted_items adds by hand", names)

    changes: dict[str, list[str]] = defaultdict(list)
    for old_name, new_name in pairs:
        before, after = old[old_name], new[new_name]
        label = old_name if old_name == new_name else f"{old_name} -> {new_name}"
        if any(effective(before, field_name) != effective(after, field_name)
               for field_name in (ITEM_FIELD_RARITY, ITEM_FIELD_RARITY_LEVEL)):
            changes["rarity"].append(
                f"{label}: {effective(before, ITEM_FIELD_RARITY)}/{effective(before, ITEM_FIELD_RARITY_LEVEL)} -> "
                f"{effective(after, ITEM_FIELD_RARITY)}/{effective(after, ITEM_FIELD_RARITY_LEVEL)} "
                f"({token_price(before)} -> {token_price(after)})")
        for field_name in (ITEM_FIELD_ALWAYS_AVAILABLE, ITEM_FIELD_BANNED, ITEM_FIELD_ATTUNEMENT,
                           ITEM_FIELD_CONSUMABLE, ITEM_FIELD_OFFICIAL, ITEM_FIELD_VARIANTS, ITEM_FIELD_PRICE):
            if effective(before, field_name) != effective(after, field_name):
                changes[field_name].append(
                    f"{label}: {effective(before, field_name)!r} -> {effective(after, field_name)!r}")
        if before.get(ITEM_FIELD_DESCRIPTION) != after.get(ITEM_FIELD_DESCRIPTION):
            changes[ITEM_FIELD_DESCRIPTION].append(label)

    change_messages = (
        ("rarity", WARN, "Rarity or rarity_level differs from today's catalog, whose minor/major values come from "
                         "Xanathar's Guide to Everything: today's value wins (plan Q16), so restore it"),
        (ITEM_FIELD_ALWAYS_AVAILABLE, WARN, "always_available changes: the item moves between the static and "
                                            "the random shop"),
        (ITEM_FIELD_BANNED, WARN, "banned changes: the item leaves or rejoins the shops"),
        (ITEM_FIELD_VARIANTS, WARN, "variants change"),
        (ITEM_FIELD_ATTUNEMENT, NOTE, "attunement changes"),
        (ITEM_FIELD_CONSUMABLE, NOTE, "consumable changes (consumables aren't added to inventories when bought)"),
        (ITEM_FIELD_OFFICIAL, NOTE, "official changes"),
        (ITEM_FIELD_PRICE, NOTE, "price changes"),
        (ITEM_FIELD_DESCRIPTION, NOTE, "Description changes"),
    )
    for key, level, message in change_messages:
        if changes[key]:
            report.add(level, f"{message} ({len(changes[key])})", changes[key])

    compare_shops(old, new, pairs, report, old_static, old_pool)

    if usage is None:
        report.add(NOTE, "OLD holds only the catalog, so player inventories, reserved items and the magic "
                         "shop weren't cross-checked. Pass a full dump or --old firebase for that")
        return
    for title, names in (("removed", gone), ("renamed", sorted(renames))):
        for what, holders in (("inventories", usage["owned"]), ("reserved items", usage["reserved"])):
            held = [f"{name if title == 'removed' else f'{name} -> {renames[name]}'}: "
                    f"{', '.join(sorted(holders[name]))}" for name in names if name in holders]
            if held:
                report.add(NOTE, f"Items in players' {what} that would be {title}. Their copies keep working "
                                 "(inventories store whole items), but they can't be bought again under that name",
                           held)
        in_shop = [name for name in names if name in usage["shop"]]
        if in_shop:
            report.add(NOTE, f"Items in the current magic shop that would be {title}: still sold from the shop's "
                             "own copies until the next shop is generated", in_shop)

    new_by_casefold = {name.casefold(): item for name, item in new.items()}
    holders_by_casefold: dict[str, set] = defaultdict(set)
    for holders in (usage["owned"], usage["reserved"]):
        for name, who in holders.items():
            if isinstance(name, str):
                holders_by_casefold[name.casefold()] |= who
    owned_banned = [f"{name}: {len(holders_by_casefold[name.casefold()])} players"
                    for name, item in sorted(new.items())
                    if is_true(item, ITEM_FIELD_BANNED) and name.casefold() in holders_by_casefold]
    if owned_banned:
        report.add(WARN, f"Banned, but players own it: unban it unless there's a reason (plan Q17) "
                         f"({len(owned_banned)})", owned_banned)
    for what, holders in (("inventories", usage["owned"]), ("reserved items", usage["reserved"])):
        unusable = [f"{name}: {item.get(ITEM_FIELD_RARITY)!r}/{item.get(ITEM_FIELD_RARITY_LEVEL)!r}, held by "
                    f"{', '.join(sorted(holders[name]))}"
                    for name in sorted(n for n in holders if isinstance(n, str))
                    for item in [new_by_casefold.get(name.casefold())] if item is not None and not priceable(item)]
        if unusable:
            report.add(WARN, f"Items in players' {what} whose new catalog entry can't be priced. Once step 9 "
                             "reads copies from the catalog row, these couldn't be loaded or refunded", unusable)


def compare_shops(old: dict, new: dict, pairs: list[tuple[str, str]], report: Report, old_static, old_pool):
    """Today's shops, under the rules OLD was made for, against the new catalog's."""
    def shop(item: dict, static, pool) -> Optional[str]:
        if static(item):
            return "static"
        if pool(item) and drawable(item):
            return "random"
        return None

    old_sizes = (sum(old_static(item) for item in old.values()),
                 sum(old_pool(item) and drawable(item) for item in old.values()))
    new_sizes = (sum(in_static_shop(item) for item in new.values()),
                 sum(in_random_pool(item) and drawable(item) for item in new.values()))
    report.add(NOTE, "Shop sizes, today's catalog -> new catalog",
               [f"static shop: {old_sizes[0]} -> {new_sizes[0]}",
                f"random shop, drawable items: {old_sizes[1]} -> {new_sizes[1]}"])

    moves: dict[tuple, list[str]] = defaultdict(list)
    for old_name, new_name in pairs:
        before = shop(old[old_name], old_static, old_pool)
        after = shop(new[new_name], in_static_shop, in_random_pool)
        if before != after:
            item = new[new_name]
            label = old_name if old_name == new_name else f"{old_name} -> {new_name}"
            if after is None:
                reasons = []
                if is_true(item, ITEM_FIELD_BANNED):
                    reasons.append("banned")
                elif is_common(item):
                    reasons.append("common, not always_available")
                elif not priceable(item):
                    reasons.append(f"rarity_level {item.get(ITEM_FIELD_RARITY_LEVEL)!r}")
                label += f" ({'; '.join(reasons)})"
            moves[(before, after)].append(label)
    move_messages = (
        (("static", "random"), WARN, "Leave the static shop for the random shop"),
        (("static", None), WARN, "Leave the static shop and can't be bought any more"),
        (("random", None), WARN, "Leave the random shop and can't be bought any more"),
        (("random", "static"), NOTE, "Move from the random shop to the static shop"),
        ((None, "static"), NOTE, "Kept items that join the static shop"),
        ((None, "random"), NOTE, "Kept items that join the random shop"),
    )
    for key, level, message in move_messages:
        if moves[key]:
            report.add(level, f"{message} ({len(moves[key])})", sorted(moves[key]))


def extract_usage(dump: Optional[dict], env: str) -> Optional[dict]:
    if dump is None:
        return None
    root = (dump.get("test") or {}) if env == "test" else dump
    players = root.get("players") or {}
    owned: dict[str, set] = defaultdict(set)
    reserved: dict[str, set] = defaultdict(set)

    def entries(value):
        if isinstance(value, dict):
            return [v for v in value.values() if isinstance(v, dict)]
        if isinstance(value, list):
            return [v for v in value if isinstance(v, dict)]
        return []

    def player_label(player_id) -> str:
        player = players.get(player_id)
        return (player.get("name") if isinstance(player, dict) else None) or str(player_id)

    for player_id, inventory in (root.get("player_inventories") or {}).items():
        for item in entries(inventory):
            owned[item.get(ITEM_FIELD_NAME)].add(player_label(player_id))
    for player_id, player in players.items():
        if not isinstance(player, dict):
            continue
        for item in entries(player.get("inventory")):  # players not yet migrated to player_inventories
            owned[item.get(ITEM_FIELD_NAME)].add(player_label(player_id))
        for item in entries(player.get("reserved_items")):
            reserved[item.get(ITEM_FIELD_NAME)].add(player_label(player_id))
    shop = {item.get(ITEM_FIELD_NAME) for item in entries(root.get("magic_shop_items"))}
    return {"owned": owned, "reserved": reserved, "shop": shop}


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("new", help="the new item JSON, or 'sqlite:<path>'")
    parser.add_argument("--old", help="the current data: a JSON export or full dump, 'firebase' to read it "
                                      "live, or 'sqlite:<path>' (both read-only)")
    parser.add_argument("--env", choices=("prod", "test"), default="prod",
                        help="whose players and magic shop to cross-check (default: prod)")
    parser.add_argument("--shop-runs", type=int, default=25,
                        help="magic shops generated per party scenario (default: 25)")
    parser.add_argument("--full", action="store_true", help=f"list every item, not just the first {DETAIL_LIMIT}")
    args = parser.parse_args(argv)

    try:
        new = load_dataset(args.new, args.env)
        old = load_dataset(args.old, args.env) if args.old else None
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"New: {new.label} ({new.shape}, {len(new.entries)} entries)")
    if old:
        print(f"Old: {old.label} ({old.shape}, {len(old.entries)} entries)")

    report = Report(full=args.full)
    report.section("1. Format of the new catalog")
    catalog, bad = check_format(new, report)
    report.section("2. Dry run through the app's code")
    dry_run(catalog, bad, report, args.shop_runs)
    report.section("3. Comparison with the current data")
    if old:
        rules = (in_static_shop, in_random_pool) if args.old.startswith(SQLITE_PREFIX) \
            else (old_in_static_shop, old_in_random_pool)
        compare(index_by_name(old.entries), catalog, extract_usage(old.dump, args.env), report, *rules)
    else:
        report.add(NOTE, "Skipped: pass --old to compare with the current data")
    report.print()
    return 1 if report.count(ERROR) else 0


if __name__ == "__main__":
    sys.exit(main())
