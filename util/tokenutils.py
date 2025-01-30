from model.tokenrarity import TokenRarity
from model.tokenconversionresult import TokenConversionResult
from typing import Optional


def calculate_token_conversion(
        value: int,
        from_rarity: TokenRarity,
        to_rarity: TokenRarity
) -> Optional[TokenConversionResult]:
    # Cannot convert from higher to lower rarity.
    if from_rarity.value <= to_rarity.value:
        return None

    # 1:1
    return TokenConversionResult(
        subtracted=value,
        from_rarity=from_rarity,
        added=value,
        to_rarity=to_rarity
    )
