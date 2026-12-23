from sqlalchemy import select
from sqlalchemy.exc import StatementError
from typing import Optional

from db.database import session_scope
from db.tables import Item
from source.sourcefields import *
from util.utils import COMMON, RARITIES, TYPE_MINOR, now_millis

# The item table in SQLite. itemssource.py is the Firebase catalog it replaced.

ITEM_ORIGIN_CATALOG = 'catalog'
ITEM_ORIGIN_PLAYER_COPY = 'player_copy'
ITEM_ORIGIN_DUMMY = 'dummy'


def _item_to_dict(item: Item) -> dict:
    """An item in the shape the Firebase catalog had, plus its id."""
    item_data = {
        ITEM_FIELD_ID: item.id,
        ITEM_FIELD_NAME: item.name,
        ITEM_FIELD_DESCRIPTION: item.description,
        ITEM_FIELD_PRICE: item.price,
        ITEM_FIELD_RARITY: item.rarity,
        ITEM_FIELD_RARITY_LEVEL: item.rarity_level or "",
        ITEM_FIELD_ATTUNEMENT: item.attunement,
        ITEM_FIELD_CONSUMABLE: item.consumable,
        ITEM_FIELD_OFFICIAL: item.official,
        ITEM_FIELD_BANNED: item.banned,
        ITEM_FIELD_ALWAYS_AVAILABLE: item.always_available,
    }
    # Firebase stores no nulls, so clients know an item without variants by the missing key.
    if item.variants is not None:
        item_data[ITEM_FIELD_VARIANTS] = item.variants
    return item_data


def _lowercase_values(values) -> list[str]:
    return [value.lower() for value in ([values] if isinstance(values, str) else values)]


def get_items(*, banned: Optional[bool] = None, always_available: Optional[bool] = None, rarity=None,
              rarity_level=None, attunement: Optional[bool] = None, consumable: Optional[bool] = None,
              official: Optional[bool] = None, in_catalog: Optional[bool] = True, ids=None) -> list[dict]:
    """The items that match every given filter, sorted by name. None means "any".

    rarity and rarity_level take one value or several, in any capitalization. Items that
    aren't in the catalog are left out unless in_catalog says otherwise.
    """
    query = select(Item).order_by(Item.name)
    for column, wanted in (
        (Item.banned, banned),
        (Item.always_available, always_available),
        (Item.attunement, attunement),
        (Item.consumable, consumable),
        (Item.official, official),
        (Item.in_catalog, in_catalog),
    ):
        if wanted is not None:
            query = query.where(column == wanted)
    if rarity is not None:
        query = query.where(Item.rarity.in_(_lowercase_values(rarity)))
    if rarity_level is not None:
        query = query.where(Item.rarity_level.in_(_lowercase_values(rarity_level)))
    if ids is not None:
        query = query.where(Item.id.in_(ids))
    with session_scope() as session:
        return [_item_to_dict(item) for item in session.scalars(query)]


def get_item_by_name(name: str) -> Optional[dict]:
    """The item with this name in any capitalization, in the catalog or not."""
    with session_scope() as session:
        item = session.scalars(select(Item).where(Item.name == name)).first()
        return None if item is None else _item_to_dict(item)


# Inventories, reserved items and the magic shop are in Firebase, and refer to items by
# item_id. The sources that read and write them use the next two functions, so the rest of
# the app, and its clients, always see whole items.


def fill_in_items(entries: list[Optional[dict]]):
    """Add the item's data to every entry that refers to an item, in place.

    What an entry stores itself wins over the item's row: its rarity and rarity_level are the
    ones the copy was bought at, and refunds depend on them. An entry in the old format, a
    whole copy of the item without item_id, stays as it is.
    """
    references = [entry for entry in entries if entry is not None and ITEM_REFERENCE_FIELD_ITEM_ID in entry]
    if not references:
        return
    item_ids = {entry[ITEM_REFERENCE_FIELD_ITEM_ID] for entry in references}
    items_by_id = {item.pop(ITEM_FIELD_ID): item for item in get_items(ids=item_ids, in_catalog=None)}
    for item_id in item_ids - items_by_id.keys():
        print(f"Firebase refers to item {item_id}, which isn't in the item table.")
        items_by_id[item_id] = _unknown_item(item_id)
    for entry in references:
        entry.update({**items_by_id[entry[ITEM_REFERENCE_FIELD_ITEM_ID]], **entry})


def _unknown_item(item_id) -> dict:
    """Stands in for a missing row. Has a price, so that its player still loads, and is banned, so no shop sells it."""
    return {
        ITEM_FIELD_NAME: f'Unknown item #{item_id}',
        ITEM_FIELD_DESCRIPTION: '*this item is missing from the database*',
        ITEM_FIELD_PRICE: '',
        ITEM_FIELD_RARITY: COMMON,
        ITEM_FIELD_RARITY_LEVEL: TYPE_MINOR,
        ITEM_FIELD_ATTUNEMENT: False,
        ITEM_FIELD_CONSUMABLE: False,
        ITEM_FIELD_OFFICIAL: False,
        ITEM_FIELD_BANNED: True,
        ITEM_FIELD_ALWAYS_AVAILABLE: False,
    }


def to_item_references(entries: Optional[list[Optional[dict]]], own_fields: tuple) -> list[dict]:
    """The entries as Firebase stores them: item_id, the rarity and rarity_level, and own_fields.

    An entry without item_id gets the id of the item with its name.
    """
    entries = [entry for entry in entries or [] if entry is not None]
    whole_copies = [entry for entry in entries if entry.get(ITEM_REFERENCE_FIELD_ITEM_ID) is None]
    if whole_copies:
        for entry, item_id in zip(whole_copies, get_or_create_item_ids(whole_copies, ITEM_ORIGIN_PLAYER_COPY)):
            entry[ITEM_REFERENCE_FIELD_ITEM_ID] = item_id
    stored_fields = (ITEM_REFERENCE_FIELD_ITEM_ID, ITEM_FIELD_RARITY, ITEM_FIELD_RARITY_LEVEL, *own_fields)
    return [{field: entry[field] for field in stored_fields if entry.get(field) is not None} for entry in entries]


def get_or_create_item_ids(items: list[dict], origin: str) -> list[int]:
    """The id of each item's row, matched by name in any capitalization, in the catalog or not.

    An item that no row matches gets a new one, outside the catalog.
    """
    now = now_millis()
    item_ids = []
    with session_scope() as session:
        for item in items:
            row = session.scalars(select(Item).where(Item.name == item[ITEM_FIELD_NAME])).first()
            if row is None:
                row = Item(**_columns_outside_catalog(item, origin), created_at=now, updated_at=now)
                session.add(row)
                session.flush()  # hands out the id
            item_ids.append(row.id)
    return item_ids


def _catalog_item_columns(item: dict) -> dict:
    """The columns of an item of the catalog JSON. A missing field stays None, for the table to refuse."""
    rarity = item.get(ITEM_FIELD_RARITY)
    rarity_level = item.get(ITEM_FIELD_RARITY_LEVEL)
    columns = {
        ITEM_FIELD_NAME: item.get(ITEM_FIELD_NAME),
        ITEM_FIELD_DESCRIPTION: item.get(ITEM_FIELD_DESCRIPTION),
        ITEM_FIELD_PRICE: item.get(ITEM_FIELD_PRICE),
        ITEM_FIELD_RARITY: rarity.lower() if isinstance(rarity, str) else rarity,
        ITEM_FIELD_RARITY_LEVEL: (rarity_level.lower() if isinstance(rarity_level, str) else rarity_level) or None,
        ITEM_FIELD_ATTUNEMENT: item.get(ITEM_FIELD_ATTUNEMENT),
        ITEM_FIELD_VARIANTS: item.get(ITEM_FIELD_VARIANTS) or None,
        ITEM_FIELD_IN_CATALOG: True,
        ITEM_FIELD_ORIGIN: ITEM_ORIGIN_CATALOG,
    }
    # The fields the Firebase catalog could leave out, which then counted as false.
    for field in (ITEM_FIELD_CONSUMABLE, ITEM_FIELD_OFFICIAL, ITEM_FIELD_BANNED, ITEM_FIELD_ALWAYS_AVAILABLE):
        columns[field] = False if item.get(field) is None else item[field]
    return columns


def _columns_outside_catalog(item: dict, origin: str) -> dict:
    """The columns of an item only players own. No shop sells it, but the table's shop rules apply to it too."""
    columns = {**_catalog_item_columns(item), ITEM_FIELD_IN_CATALOG: False, ITEM_FIELD_ORIGIN: origin}
    if columns[ITEM_FIELD_RARITY] not in RARITIES or columns[ITEM_FIELD_RARITY_LEVEL] is None:
        columns[ITEM_FIELD_BANNED] = True
    if columns[ITEM_FIELD_RARITY] == COMMON and not columns[ITEM_FIELD_BANNED]:
        columns[ITEM_FIELD_ALWAYS_AVAILABLE] = True
    return columns


def import_catalog(items: list[dict], dry_run: bool) -> dict:
    """Make these items the whole catalog, in one transaction.

    An item updates the row with its name, in any capitalization and in the catalog or
    not, or becomes a new row. A catalog row that no item matches leaves the catalog, but
    stays in the table, because inventories may refer to it. If the table refuses any
    item, nothing is written, and a dry run never writes.

    Returns what changed, or would have:
    {'created': [name], 'updated': {name: {field: (before, after)}}, 'retired': [name], 'refused': [(name, reason)]}
    """
    if not items:
        raise ValueError("An empty catalog would retire every item.")
    now = now_millis()
    created, updated, retired, refused = [], {}, [], []
    with session_scope() as session:
        rows_by_name = {row.name.casefold(): row for row in session.scalars(select(Item))}
        imported_names = set()
        for item in items:
            name = item.get(ITEM_FIELD_NAME)
            if not isinstance(name, str):
                refused.append((repr(name), "the name isn't a string"))
                continue
            if name.casefold() in imported_names:
                refused.append((name, "another item has the same name, ignoring capitalization"))
                continue
            imported_names.add(name.casefold())

            columns = _catalog_item_columns(item)
            row = rows_by_name.get(name.casefold())
            changes = {} if row is None else {
                field: (getattr(row, field), value) for field, value in columns.items() if getattr(row, field) != value
            }
            try:
                # A savepoint per item, so that one the table refuses doesn't hide the next ones.
                with session.begin_nested():
                    if row is None:
                        session.add(Item(**columns, created_at=now, updated_at=now))
                    elif changes:
                        for field, (_, value) in changes.items():
                            setattr(row, field, value)
                        row.updated_at = now
            except StatementError as error:
                refused.append((name, str(error.orig)))
                continue
            if row is None:
                created.append(name)
            elif changes:
                updated[name] = changes

        for casefolded_name, row in rows_by_name.items():
            if row.in_catalog and casefolded_name not in imported_names:
                row.in_catalog = False
                row.updated_at = now
                retired.append(row.name)

        if dry_run or refused:
            session.rollback()
    return {'created': created, 'updated': updated, 'retired': retired, 'refused': refused}
