from firebase_admin import db
from datetime import datetime
from typing import Optional


global shop_ref
global last_shop_date


def init_shop_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global shop_ref
    global last_shop_date
    shop_ref = db.reference(f"{prefix}/magic_shop_items")
    last_shop_date = db.reference(f"{prefix}/magic_shop_last_date")


def get_magic_shop_items() -> list:
    return shop_ref.get()


def set_in_magic_shop(items: list):
    shop_ref.set(items)
    last_shop_date.set(int(datetime.now().timestamp()))


def get_magic_shop_last_date() -> Optional[int]:
    return last_shop_date.get()
