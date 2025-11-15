from source import rolessource


def set_role_id(role_name, role_id):
    rolessource.set_role_id(role_name, role_id)


def get_role_id(role_name) -> str:
    return rolessource.get_role_id(role_name)


def delete_role_id(role_name):
    rolessource.delete_role_id(role_name)
