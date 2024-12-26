from firebase_admin import db
from source.sourcefields import *
from typing import Optional


global players_ref
global players_path


def init_players_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global players_path
    players_path = f"{prefix}/players"
    global players_ref
    players_ref = db.reference(players_path)


def get_player(player_id) -> Optional[dict]:
    string_id = str(player_id)
    player_data = players_ref.order_by_key().equal_to(string_id).get()
    if player_data:
        return player_data[string_id]
    return None


def get_players(player_ids: list) -> dict:
    player_list = dict()
    all_players = players_ref.get()
    for player_id in all_players:
        if player_id in player_ids:
            player_list[player_id] = all_players[player_id]
    return player_list


def get_players_by_status(player_status: str) -> dict:
    return players_ref.order_by_child(PLAYER_FIELD_PLAYER_STATUS).equal_to(player_status).get()


def get_all_players() -> dict:
    return players_ref.get()


def update_in_players(player_data):
    players_ref.update(player_data)


def delete_player(player_id):
    player_ref = db.reference(f'{players_path}/{player_id}')
    player_ref.delete()
