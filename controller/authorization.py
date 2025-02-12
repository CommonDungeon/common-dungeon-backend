from provider import authorizationprovider
from typing import Optional
import os
from dotenv import load_dotenv
from controller import characters
from model.session import Session
from request import requestutils

load_dotenv()


def is_admin(token) -> bool:
    return check_common_authority(
        token, lambda session: characters.is_admin(session.player_session_data.player_id))


def is_at_least_moderator(token) -> bool:
    return check_common_authority(
        token, lambda session: characters.is_at_least_moderator(session.player_session_data.player_id))


def is_at_least_regular(token) -> bool:
    return check_common_authority(
        token, lambda session: characters.is_at_least_regular(session.player_session_data.player_id))


def check_common_authority(token, particular_check) -> bool:
    discord_bot_secret = os.getenv("DISCORD_BOT_SECRET")
    test_discord_bot_secret = os.getenv("TEST_DISCORD_BOT_SECRET")
    if discord_bot_secret == token or test_discord_bot_secret == token:
        return True
    session = get_session(token)
    if session:
        return particular_check(session)


def add_session(session: Session):
    authorizationprovider.add_session(session)


def get_session(auth_token: str) -> Optional[Session]:
    if requestutils.check_bot_secret(auth_token):
        return None
    return authorizationprovider.get_session(auth_token)


def remove_session(auth_token: str):
    authorizationprovider.remove_session(auth_token)
