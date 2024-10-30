from typing import Optional
from flask import request
import requests


def extract_token() -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if auth_header:
        token = auth_header.split(" ")[1]  # Extract the token from "Bearer <token>"
        return token
    return None


def check_discord_token(token):
    url = "https://discord.com/api/v10/users/@me"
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
