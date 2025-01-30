from enum import Enum
from typing import Optional


class TokenRarity(Enum):
    Common = 1
    Uncommon = 2
    Rare = 3
    VeryRare = 4
    Legendary = 5


def token_rarity_from_name(token_rarity_name: str) -> Optional[TokenRarity]:
    token_rarity_name_lower = token_rarity_name.lower()
    if token_rarity_name_lower == TokenRarity.Common.name.lower():
        return TokenRarity.Common
    elif token_rarity_name_lower == TokenRarity.Uncommon.name.lower():
        return TokenRarity.Uncommon
    elif token_rarity_name_lower == TokenRarity.Rare.name.lower():
        return TokenRarity.Rare
    elif token_rarity_name_lower == TokenRarity.VeryRare.name.lower():
        return TokenRarity.VeryRare
    elif token_rarity_name_lower == TokenRarity.Legendary.name.lower():
        return TokenRarity.Legendary
    else:
        return None
