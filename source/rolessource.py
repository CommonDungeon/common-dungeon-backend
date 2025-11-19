from firebase_admin import db
from typing import Optional


global server_role_ids_ref
global server_role_ids_path


def init_roles_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global server_role_ids_path
    server_role_ids_path = f"{prefix}/server_role_ids"
    global server_role_ids_ref
    server_role_ids_ref = db.reference(server_role_ids_path)


def set_role_id(role_name, role_id):
    server_role_ids_ref.update(
        {
            f'{role_name}': f'{role_id}'
        }
    )


def get_role_id(role_name) -> Optional[str]:
    data = server_role_ids_ref.get()
    if data is None:
        return None
    return data.get(f'{role_name}')


def delete_role_id(role_name):
    db.reference(f'{server_role_ids_path}/{role_name}').delete()
