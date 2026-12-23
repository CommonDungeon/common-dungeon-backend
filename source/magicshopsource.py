from firebase_admin import db
from datetime import datetime
from typing import Optional
from source import itemtablesource
from source.sourcefields import *


global shop_ref
global last_shop_date

# What a magic shop entry stores besides the reference to its item.
SHOP_ENTRY_FIELDS = (
    INVENTORY_ITEM_FIELD_INDEX, INVENTORY_ITEM_FIELD_QUANTITY, INVENTORY_ITEM_FIELD_SELLABLE, SHOP_ITEM_FIELD_SOLD
)


def init_shop_source(prefix: str):
    global shop_ref
    global last_shop_date
    shop_ref = db.reference(f"{prefix}/magic_shop_items")
    last_shop_date = db.reference(f"{prefix}/magic_shop_last_date")


def get_magic_shop_items() -> list:
    items = shop_ref.get()
    itemtablesource.fill_in_items(items or [])
    return items


def set_in_magic_shop(items: list):
    shop_ref.set(itemtablesource.to_item_references(items, SHOP_ENTRY_FIELDS))
    last_shop_date.set(int(datetime.now().timestamp()))


def get_magic_shop_last_date() -> Optional[int]:
    return last_shop_date.get()
