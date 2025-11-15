from source import rolessource
from typing import Optional


def set_role_id(role_name, role_id):
    rolessource.set_role_id(role_name, role_id)


def get_role_id(role_name) -> Optional[str]:
    return rolessource.get_role_id(role_name)


def delete_role_id(role_name):
    rolessource.delete_role_id(role_name)
