from typing import Optional
from flask import request, jsonify
import requests
import os
from dotenv import load_dotenv
from controller import authorization
from model.session import Session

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
    discord_bot_secret = os.getenv("DISCORD_BOT_SECRET")
    test_discord_bot_secret = os.getenv("TEST_DISCORD_BOT_SECRET")
    return bot_secret == discord_bot_secret or bot_secret == test_discord_bot_secret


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


def extract_player_id(token):
    session: Optional[Session] = authorization.get_session(token)
    return session.player_session_data.player_id if session else request.json['player_id']
