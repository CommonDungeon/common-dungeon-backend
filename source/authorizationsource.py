from firebase_admin import db
from typing import Optional


global authorization_ref
global authorization_path


def init_authorization_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global authorization_path
    authorization_path = f"{prefix}/authorization"
    global authorization_ref
    authorization_ref = db.reference(f"{authorization_path}")


def add_session(auth_token: str, user_data: dict):
    data = {auth_token: user_data}
    authorization_ref.update(data)


def get_session(auth_token: str) -> Optional[dict]:
    user_data = authorization_ref.order_by_key().equal_to(auth_token).get()
    if user_data:
        return user_data[auth_token]
    return None


def remove_session(auth_token: str):
    db.reference(f"{authorization_path}/{auth_token}").delete()
