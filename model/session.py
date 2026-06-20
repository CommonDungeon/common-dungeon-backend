from model.playersessiondata import PlayerSessionData


class Session:
    def __init__(self, auth_token: str, player_session_data: PlayerSessionData):
        self.auth_token: str = auth_token
        self.player_session_data: PlayerSessionData = player_session_data

    def to_json_without_token(self) -> dict:
        return {
            'auth_token': self.auth_token,
            'id': self.player_session_data.player_id,
            'username': self.player_session_data.username,
            'global_name': self.player_session_data.global_name,
            'avatar': self.player_session_data.avatar
        }

    @staticmethod
    def from_json(auth_token, player_session_data_json: dict):
        return Session(
            auth_token=auth_token,
            player_session_data=PlayerSessionData(
                player_id=player_session_data_json['id'],
                username=player_session_data_json['username'],
                global_name=player_session_data_json.get('global_name') or player_session_data_json['username'],
                avatar=player_session_data_json['avatar'] if 'avatar' in player_session_data_json else
                'https://cdn.discordapp.com/embed/avatars/0.png'
            )
        )
