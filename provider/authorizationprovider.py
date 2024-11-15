from source import authorizationsource
from typing import Optional
from model.session import Session


def add_session(session_data: Session):
    user_data = session_data.to_json_without_token()
    authorizationsource.add_session(session_data.auth_token, user_data)


def get_session(auth_token: str) -> Optional[Session]:
    session_data = authorizationsource.get_session(auth_token)
    if session_data:
        return Session.from_json(auth_token=auth_token, player_session_data_json=session_data)
    else:
        return None


def remove_session(auth_token: str):
    authorizationsource.remove_session(auth_token)
