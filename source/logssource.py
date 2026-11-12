from firebase_admin import db
from model.addsessiondata import AddSessionData
from model.tokenconversionresult import TokenConversionResult
from datetime import datetime
from model.tokenrarity import TokenRarity, token_rarity_to_name
from source.sourcefields import NODE_FIELD_ID, NODE_FIELD_PARENT_ID, NODE_FIELD_NAME, RULE_FIELD_BODY

global logs_ref
global logs_path


def init_logs_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global logs_path
    logs_path = f"{prefix}/logs"
    global logs_ref
    logs_ref = db.reference(logs_path)


def get_all_session_logs():
    return db.reference(f'{logs_path}/add_session').get()


def get_session_logs_range(start_timestamp: int, end_timestamp: int):
    all_logs = db.reference(f'{logs_path}/add_session').get()
    if not all_logs or not isinstance(all_logs, dict):
        return {}

    filtered_logs = {
        timestamp: log_data
        for timestamp, log_data in all_logs.items()
        if start_timestamp <= int(timestamp) <= end_timestamp
    }
    return filtered_logs


def get_session_logs_for_period(period_millis: int):
    now_seconds = int(datetime.now().timestamp())
    cutoff_seconds = now_seconds - (period_millis // 1000)
    all_logs = db.reference(f'{logs_path}/add_session').get()
    if not all_logs or not isinstance(all_logs, dict):
        return {}

    filtered_logs = {
        timestamp: log_data
        for timestamp, log_data in all_logs.items()
        if cutoff_seconds <= int(timestamp) <= now_seconds
    }
    # Newest log first.
    return dict(sorted(filtered_logs.items(), key=lambda item: int(item[0]), reverse=True))


def log_add_session(moderator_name, player_id_to_data: dict[str, AddSessionData]) -> dict:
    add_session_ref = db.reference(f'{logs_path}/add_session')
    log_dict = dict()
    log_dict['moderator_name'] = moderator_name
    for player_id in player_id_to_data:
        data = player_id_to_data[player_id]
        log_dict[player_id] = {
            'player_id': data.player_id,
            'character_name': data.character_name,
            'class_name': data.class_name,
            'is_dm': data.is_dm
        }
    timestamp_key = str(int(datetime.now().timestamp()))
    add_session_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_remove_session(moderator_name, player_id_to_data: dict[str, AddSessionData]) -> dict:
    remove_session_ref = db.reference(f'{logs_path}/remove_session')
    log_dict = dict()
    log_dict['moderator_name'] = moderator_name
    for player_id in player_id_to_data:
        data = player_id_to_data[player_id]
        log_dict[player_id] = {
            'player_id': data.player_id,
            'character_name': data.character_name,
            'class_name': data.class_name,
            'is_dm': data.is_dm
        }
    timestamp_key = str(int(datetime.now().timestamp()))
    remove_session_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_token_conversion(player_id, conversion_result: TokenConversionResult):
    timestamp_key = str(int(datetime.now().timestamp()))
    token_conversions_ref = db.reference(f'{logs_path}/token_conversions/{player_id}')
    token_conversions_ref.update({
        timestamp_key: {
            'subtracted': conversion_result.subtracted,
            'from_rarity': conversion_result.from_rarity.name,
            'added': conversion_result.added,
            'to_rarity': conversion_result.to_rarity.name
        }
    })


def log_arbitrary_token_transaction(
        moderator_name: str,
        beneficiary_player_id,
        quantity: int,
        token_rarity: TokenRarity,
        is_subtraction: bool
):
    timestamp_key = str(int(datetime.now().timestamp()))
    arbitrary_token_transaction_ref = db.reference(f'{logs_path}/arbitrary_token_transactions')
    arbitrary_token_transaction_ref.update(
        {
            timestamp_key: {
                'moderator_name': moderator_name,
                'beneficiary_player_id': beneficiary_player_id,
                'quantity': quantity,
                'token_rarity': token_rarity_to_name(token_rarity),
                'is_subtraction': is_subtraction
            }
        }
    )


def log_add_character(moderator_name: str, player_id: str, character_name: str, character_level: int, classes_data: list) -> dict:
    timestamp_key = str(int(datetime.now().timestamp()))
    add_character_ref = db.reference(f'{logs_path}/add_character')
    log_dict = {
        'moderator_name': moderator_name,
        'player_id': player_id,
        'character_name': character_name,
        'character_level': character_level,
        'classes_data': classes_data
    }
    add_character_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_add_player(moderator_name: str, player_id: str, player_name: str, character_name: str, class_name: str) -> dict:
    timestamp_key = str(int(datetime.now().timestamp()))
    add_player_ref = db.reference(f'{logs_path}/add_player')
    log_dict = {
        'moderator_name': moderator_name,
        'player_id': player_id,
        'player_name': player_name,
        'character_name': character_name,
        'class_name': class_name
    }
    add_player_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_add_to_inventory(
        moderator_name: str,
        player_id: str,
        item_name: str,
        item_rarity: str,
        item_rarity_level: str,
        sellable: bool
) -> dict:
    timestamp_key = str(int(datetime.now().timestamp()))
    add_to_inventory_ref = db.reference(f'{logs_path}/add_to_inventory')
    log_dict = {
        'moderator_name': moderator_name,
        'player_id': player_id,
        'item_name': item_name,
        'item_rarity': item_rarity,
        'item_rarity_level': item_rarity_level,
        'sellable': sellable
    }
    add_to_inventory_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_class_level_swap(
        player_id,
        character_name: str,
        class_to_remove_from: str,
        class_to_add_to: str,
        number_of_swaps: int,
        cost: int,
        total_level_swaps: int
) -> dict:
    timestamp_key = str(int(datetime.now().timestamp()))
    class_level_swaps_ref = db.reference(f'{logs_path}/class_level_swaps/{player_id}')
    log_dict = {
        'character_name': character_name,
        'class_to_remove_from': class_to_remove_from,
        'class_to_add_to': class_to_add_to,
        'number_of_swaps': number_of_swaps,
        'cost': cost,
        'total_level_swaps': total_level_swaps
    }
    class_level_swaps_ref.update({
        timestamp_key: log_dict
    })
    return log_dict


def log_delete_rule(moderator_name: str, deleted_rules: list[dict]) -> dict:
    # Milliseconds, unlike the other logs: two deletes in the same second would
    # otherwise share a key, and the second would overwrite the first.
    timestamp_key = str(int(datetime.now().timestamp() * 1000))
    delete_rule_ref = db.reference(f'{logs_path}/delete_rule')
    log_dict = {
        'moderator_name': moderator_name,
        'deleted_rules': [
            {
                'id': rule[NODE_FIELD_ID],
                'parent_id': rule[NODE_FIELD_PARENT_ID],
                'name': rule[NODE_FIELD_NAME],
                'body': rule[RULE_FIELD_BODY]
            }
            for rule in deleted_rules
        ]
    }
    delete_rule_ref.update({
        timestamp_key: log_dict
    })
    return log_dict
