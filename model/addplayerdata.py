from typing import Optional


class AddPlayerData:
    def __init__(self, player_id, player_name: str, character_name: str, class_name: str,
                 leveling_rate: Optional[float] = None):
        self.player_id = player_id
        self.player_name: str = player_name
        self.character_name: str = character_name
        self.class_name: str = class_name
        self.leveling_rate: Optional[float] = leveling_rate
