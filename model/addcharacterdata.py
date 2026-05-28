from typing import Optional


class AddCharacterDataClass:
    def __init__(self, class_name: str, class_level: int):
        self.class_name: str = class_name
        self.class_level: int = class_level


class AddCharacterData:
    def __init__(self, player_id, character_name: str, character_level: int,
                 classes_data: list[AddCharacterDataClass],
                 leveling_rate: Optional[float] = None):
        self.player_id = player_id
        self.character_name: str = character_name
        self.character_level: int = character_level
        self.classes_data: list[AddCharacterDataClass] = classes_data
        self.leveling_rate: Optional[float] = leveling_rate
