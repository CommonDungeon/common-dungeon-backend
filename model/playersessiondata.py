class PlayerSessionData:
    def __init__(self, player_id: str, username: str, global_name: str, avatar: str):
        self.player_id: str = player_id
        self.username: str = username
        self.global_name: str = global_name
        self.avatar: str = avatar
