from firebase_admin import db
from datetime import datetime
from typing import Optional


global last_backup_ref


def init_static_shop_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global last_backup_ref
    last_backup_ref = db.reference(f"{prefix}/last_backup")


def set_last_backup_timestamp_now():
    last_backup_ref.set(datetime.now().timestamp())


def get_last_backup() -> Optional[datetime]:
    last_backup_value = last_backup_ref.get()
    if not last_backup_value:
        return None
    return datetime.fromtimestamp(last_backup_ref.get())
