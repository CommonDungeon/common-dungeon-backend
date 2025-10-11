from enum import Enum
from typing import Optional
from util import utils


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


def token_rarity_to_name(token_rarity: TokenRarity) -> str:
    if token_rarity == TokenRarity.Common:
        return utils.COMMON
    elif token_rarity == TokenRarity.Uncommon:
        return utils.UNCOMMON
    elif token_rarity == TokenRarity.Rare:
        return utils.RARE
    elif token_rarity == TokenRarity.VeryRare:
        return utils.VERY_RARE
    elif token_rarity == TokenRarity.Legendary:
        return utils.LEGENDARY
    raise ValueError(f'Unhandled TokenRarity: {token_rarity.name}')
