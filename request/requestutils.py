from typing import Optional
from flask import request


def extract_token() -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if auth_header:
        token = auth_header.split(" ")[1]  # Extract the token from "Bearer <token>"
        return token
    return None
