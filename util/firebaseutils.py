import base64
from typing import Final

_PAD: Final[str] = "="  # constant so mypy & linters know this never changes


def encode_for_firebase(token: str) -> str:
    """
    Turn an arbitrary Discord access-token into a Firebase-safe key.
    Reversible by `decode_from_firebase`.

    * Uses RFC 4648 URL-safe alphabet (- and _ instead of + and /).
    * Strips trailing = padding so the result never contains forbidden chars.
    """
    if not isinstance(token, str):
        raise TypeError("token must be str")

    b64 = base64.urlsafe_b64encode(token.encode("utf-8")).decode("ascii")
    return b64.rstrip(_PAD)           # Firebase key: A-Z a-z 0-9 - _ only


def decode_from_firebase(key: str) -> str:
    """
    Reverses `encode_for_firebase`.

    Adds the padding back so the length is a multiple of 4 before decoding.
    """
    if not isinstance(key, str):
        raise TypeError("key must be str")

    # restore correct padding length (RFC 4648 §5)
    padded = key + _PAD * (-len(key) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8")
