from typing import Optional
from flask import request, jsonify
import requests
import os
from dotenv import load_dotenv
from controller import authorization
from model.session import Session
from config.environment import EnvironmentConfig

load_dotenv()


def extract_token() -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if auth_header:
        token = auth_header.split(" ")[1]  # Extract the token from "Bearer <token>"
        return token
    return None


def check_token(token) -> bool:
    return check_bot_secret(token) or check_discord_token(token)


def check_bot_secret(bot_secret) -> bool:
    bot_secret_env_key = EnvironmentConfig.get_bot_secret_env_key()
    return bot_secret == os.getenv(bot_secret_env_key)


def check_backup_password(backup_password: str) -> bool:
    return backup_password == os.getenv('BACKUP_PASSWORD')


def check_discord_token(token):
    url = "https://discord.com/api/v10/users/@me"  # TODO: remove or extract into a variable the discord api version
    headers = {
        "Authorization": f"Bearer {token}"
    }

    response = requests.get(url, headers=headers)

    if response.status_code == 200:
        return True  # Token is valid
    elif response.status_code == 401:
        return False  # Token is invalid or expired
    else:
        response.raise_for_status()  # Raise any other unexpected errors


def execute_admin_request(action):
    token = extract_token()
    if token and check_token(token) and authorization.is_admin(token):
        return action()
    else:
        return jsonify({'message': 'Unauthorized request.'}), 401


def execute_moderator_request(action):
    token = extract_token()
    if token and check_token(token) and authorization.is_at_least_moderator(token):
        return action()
    else:
        return jsonify({'message': 'Unauthorized request.'}), 401


def execute_regular_request(action):
    token = extract_token()
    if token and check_token(token) and authorization.is_at_least_regular(token):
        return action(token)
    else:
        return jsonify({'message': 'Unauthorized request.'}), 401


def execute_backup_request(action):
    token = extract_token()
    if token and check_backup_password(token):
        return action()
    return jsonify({'message': 'Unauthorized request.'}), 401


def extract_player_id(token):
    session: Optional[Session] = authorization.get_session(token)
    player_id_key = 'player_id'
    player_id = request.json[player_id_key] if player_id_key in request.json else None
    if session and player_id and str(session.player_session_data.player_id) != str(player_id):
        raise ValueError('Player ID mismatch')
    return session.player_session_data.player_id if session else player_id


def extract_moderator_name() -> str:
    moderator_name = request.json.get('moderator_name')
    moderator_name_str = str(moderator_name)
    if moderator_name and len(moderator_name_str) > 0:
        return moderator_name_str
    token = extract_token()
    session: Optional[Session] = authorization.get_session(token)
    return 'Bogdy' if check_bot_secret(token) else 'unknown' \
        if session is None else session.player_session_data.username
