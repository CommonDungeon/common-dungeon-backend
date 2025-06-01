from firebase_admin import db
from typing import Optional
from util import firebaseutils


global authorization_ref
global authorization_path


def init_authorization_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global authorization_path
    authorization_path = f"{prefix}/authorization"
    global authorization_ref
    authorization_ref = db.reference(f"{authorization_path}")


def add_session(auth_token: str, user_data: dict):
    encoded_token = firebaseutils.encode_for_firebase(auth_token)
    data = {encoded_token: user_data}
    authorization_ref.update(data)


def get_session(auth_token: str) -> Optional[dict]:
    encoded_token = firebaseutils.encode_for_firebase(auth_token)
    user_data = authorization_ref.order_by_key().equal_to(encoded_token).get()
    if user_data:
        return user_data[encoded_token]
    return None


def remove_session(auth_token: str):
    encoded_token = firebaseutils.encode_for_firebase(auth_token)
    db.reference(f"{authorization_path}/{encoded_token}").delete()
