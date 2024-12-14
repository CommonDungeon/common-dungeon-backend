class AddSessionData:
    def __init__(self, player_id, character_name, class_name, is_dm: bool):
        self.player_id = player_id
        self.character_name = character_name
        self.class_name = class_name
        self.is_dm: bool = is_dm
