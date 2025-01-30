from model.tokenrarity import TokenRarity


class TokenConversionResult:
    def __init__(self, subtracted: int, from_rarity: TokenRarity, added: int, to_rarity: TokenRarity):
        self.subtracted: int = subtracted
        self.from_rarity: TokenRarity = from_rarity
        self.added: int = added
        self.to_rarity: TokenRarity = to_rarity
