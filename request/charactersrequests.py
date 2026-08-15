from datetime import datetime, timedelta
from model.tokenrarity import TokenRarity, token_rarity_from_name
from request.flaskbase import app
from model.addsessiondata import AddSessionData
from model.addplayerdata import AddPlayerData
from model.addcharacterdata import AddCharacterData, AddCharacterDataClass
from model.playerrole import player_role_from_name
from model.playerstatus import player_status_from_name, PlayerStatus
from controller import characters
from flask import request, jsonify
from request import requestutils
from source import playerssource, logssource
from source.sourcefields import PLAYER_FIELD_LAST_PLAYED
from util import utils, charactersutils
from typing import Optional
from model.session import Session
from controller import authorization
from request.flaskbase import socketio

INACTIVE_PLAYER_THRESHOLD_DAYS = 180


@app.route('/get_player')
def get_player():
    def get_player_action(token):
        include_inventory = request.args.get('include_inventory', 'false') == 'true'
        include_characters = request.args.get('include_characters', 'false') == 'true'
        player_id = request.args.get('player_id', '')
        if len(player_id) == 0:
            return jsonify({'message': 'Player ID not provided.'}), 417
        player_data = playerssource.get_player(
            player_id=player_id,
            include_inventory=include_inventory,
            include_characters=include_characters
        )
        if not player_data:
            return jsonify({'message': f"Player data for ID '{player_id}' was not found."}), 417

        return jsonify(player_data), 200

    return requestutils.execute_regular_request(get_player_action)


@app.route('/get_all_players')
def get_all_players():
    def get_all_players_action(token):
        include_inventory = request.args.get('include_inventory', 'false') == 'true'
        include_characters = request.args.get('include_characters', 'false') == 'true'
        players_data = playerssource.get_all_players(
            include_inventory=include_inventory,
            include_characters=include_characters
        )
        return jsonify(players_data), 200

    return requestutils.execute_regular_request(get_all_players_action)


@app.route('/get_players')
def get_players():
    def get_players_action(token):
        player_ids = request.args.getlist('player_ids')
        if not player_ids or len(player_ids) == 0:
            return jsonify({'message': 'Player IDs not provided.'}), 417
        include_inventory = request.args.get('include_inventory', 'true') == 'true'
        include_characters = request.args.get('include_characters', 'true') == 'true'
        players_data = playerssource.get_players(
            player_ids=player_ids,
            include_inventory=include_inventory,
            include_characters=include_characters
        )
        return jsonify(players_data), 200

    return requestutils.execute_regular_request(get_players_action)


@app.route('/update_in_players', methods=['POST'])
def update_in_players():
    def update_in_players_action():
        request_json = request.json
        players_data = request_json.get("players_data")
        if not players_data:
            return jsonify({'message': 'Players data not provided.'}), 417

        playerssource.update_in_players(players_data)
        return jsonify({'message': 'Players updated successfully.'}), 200

    return requestutils.execute_admin_request(update_in_players_action)


@app.route('/delete_player', methods=['POST'])
def delete_player():
    def delete_player_action():
        request_json = request.json
        player_id = request_json.get('player_id')
        if not player_id:
            return jsonify({'message': 'Player ID not provided.'}), 417
        playerssource.delete_player(player_id)
        return jsonify({'message': f"Player '{player_id}' deleted successfully."}), 200

    return requestutils.execute_admin_request(delete_player_action)


@app.route('/get_inactive_players', methods=['GET'])
def get_inactive_players():
    def get_inactive_players_action():
        cutoff = int((datetime.now() - timedelta(days=INACTIVE_PLAYER_THRESHOLD_DAYS)).timestamp())
        all_players = playerssource.get_all_players(
            include_inventory=False,
            include_characters=False,
        )
        inactive = {
            player_id: player
            for player_id, player in all_players.items()
            if int(player.get(PLAYER_FIELD_LAST_PLAYED, 0)) < cutoff
        }
        return jsonify(inactive), 200

    return requestutils.execute_admin_request(get_inactive_players_action)


@app.route('/get_players_play_history', methods=['POST'])
def get_players_play_history():
    def get_players_play_history_action():
        request_json = request.json
        player_ids = request_json.get('player_ids')
        dm_player_id = request_json.get('dm_player_id')  # optional
        period_millis = request_json.get('period_millis')

        if not player_ids or not isinstance(player_ids, list):
            return jsonify({'message': 'player_ids list not provided.'}), 417
        if period_millis is None:
            return jsonify({'message': 'period_millis not provided.'}), 417
        try:
            period_millis = int(period_millis)
        except (TypeError, ValueError):
            return jsonify({'message': 'period_millis must be an integer.'}), 400

        logs = logssource.get_session_logs_for_period(period_millis)  # newest-first

        result = {
            player_id: {'played_with_any_dm': [], 'played_with_dm': []}
            for player_id in player_ids
        }
        target_ids = set(player_ids)

        for timestamp_str, entry in logs.items():
            if not isinstance(entry, dict):
                continue
            timestamp = int(timestamp_str)

            # Identify the DM of this session (participant with is_dm == True).
            session_dm_id = None
            for key, value in entry.items():
                if key == 'moderator_name' or not isinstance(value, dict):
                    continue
                if value.get('is_dm'):
                    session_dm_id = key
                    break

            for player_id in target_ids:
                if not isinstance(entry.get(player_id), dict):
                    continue
                result[player_id]['played_with_any_dm'].append(timestamp)
                if dm_player_id and session_dm_id == dm_player_id:
                    result[player_id]['played_with_dm'].append(timestamp)

        return jsonify(result), 200

    return requestutils.execute_admin_request(get_players_play_history_action)


@app.route('/set_character_max_level', methods=['POST'])
def set_character_max_level():
    def set_character_max_level_action(token):
        request_json = request.json
        player_id = requestutils.extract_player_id(token)
        character_name = request_json.get('character_name')
        max_level = request_json.get('max_level')
        if not player_id or not character_name or not max_level:
            return jsonify({
                'message': f"Missing data: player_id='{player_id}', character_name='{character_name}, max_level='{max_level}'"
            }), 417
        if characters.set_character_max_level(
            player_id=player_id,
            character_name=character_name,
            max_level=max_level
        ):
            return jsonify({
                'message': f"Successfully set the max level of {character_name} to {max_level}."
            }), 200
        return jsonify({'message', f"Could NOT set the max level of {character_name} to {max_level}."}), 417

    return requestutils.execute_regular_request(set_character_max_level_action)


@app.route('/set_character_leveling_rate', methods=['POST'])
def set_character_leveling_rate():
    def set_character_leveling_rate_action(token):
        request_json = request.json
        player_id = requestutils.extract_player_id(token)
        character_name = request_json.get('character_name')
        leveling_rate = request_json.get('leveling_rate')
        if not player_id or not character_name or leveling_rate is None:
            return jsonify({
                'message': f"Missing data: player_id='{player_id}', "
                           f"character_name='{character_name}', leveling_rate='{leveling_rate}'"
            }), 417
        if characters.set_character_leveling_rate(
            player_id=player_id,
            character_name=character_name,
            leveling_rate=leveling_rate
        ):
            return jsonify({
                'message': f"Successfully set the leveling rate of {character_name} to {leveling_rate}."
            }), 200
        return jsonify({
            'message': f"Could NOT set the leveling rate of {character_name} to {leveling_rate}."
        }), 417

    return requestutils.execute_regular_request(set_character_leveling_rate_action)


@app.route('/get_active_players')
def get_active_players():
    def get_active_players_action(token):
        include_inventory = request.args.get('include_inventory', 'false') == 'true'
        include_characters = request.args.get('include_characters', 'false') == 'true'
        return playerssource.get_players_by_status(
            player_status=PlayerStatus.Active.name,
            include_inventory=include_inventory,
            include_characters=include_characters
        )

    return requestutils.execute_regular_request(get_active_players_action)


@app.route('/get_own_player_data')
def get_own_player_data():
    def get_own_player_data_action(token):
        include_inventory = request.args.get('include_inventory', 'false') == 'true'
        include_characters = request.args.get('include_characters', 'false') == 'true'
        session: Optional[Session] = authorization.get_session(token)
        player_id = session.player_session_data.player_id
        player_data = playerssource.get_player(
            player_id,
            include_inventory=include_inventory,
            include_characters=include_characters
        )
        player_data['player_id'] = player_id
        return jsonify(player_data), 200

    return requestutils.execute_regular_request(get_own_player_data_action)


@app.route('/get_own_characters')
def get_own_characters():
    def get_own_characters_action(token):
        session: Optional[Session] = authorization.get_session(token)
        player_id = session.player_session_data.player_id
        characters_data = playerssource.get_player_characters(player_id)
        return jsonify(characters_data), 200

    return requestutils.execute_regular_request(get_own_characters_action)


@app.route('/add_player_session', methods=['POST'])
def add_player_session():
    def add_player_session_action():
        request_json = request.json
        player_id_to_data = dict()
        player_ids = list()
        players_data = request_json.get('players_data')
        for player_data in players_data:
            player_id = player_data['player_id']
            class_name = '' if 'class_name' not in player_data or player_data['class_name'] is None else player_data[
                'class_name']
            player_ids.append(player_id)
            player_id_to_data[player_id] = AddSessionData(
                player_id=player_id,
                character_name=player_data['character_name'],
                class_name=None if len(class_name) <= 0 else class_name,
                is_dm=player_data['is_dm']
            )
        if characters.add_session(player_id_to_data):
            log_data = logssource.log_add_session(requestutils.extract_moderator_name(), player_id_to_data)
            socketio.emit('refresh_player_messages', {'player_ids': player_ids})
            print(f'Session added: {log_data}')
            return jsonify(
                {
                    'message': 'Session added.',
                    'log_data': log_data
                }
            ), 200
        else:
            return jsonify({'message': 'Could not add session.'}), 418

    return requestutils.execute_moderator_request(add_player_session_action)


@app.route('/remove_player_session', methods=['POST'])
def remove_player_session():
    def remove_player_session_action():
        request_json = request.json
        player_id_to_data = dict()
        player_ids = list()
        players_data = request_json.get('players_data')
        for player_data in players_data:
            player_id = player_data['player_id']
            player_ids.append(player_id)
            player_id_to_data[player_id] = AddSessionData(
                player_id=player_id,
                character_name=player_data['character_name'],
                class_name=player_data['class_name'],
                is_dm=player_data['is_dm']
            )
        if characters.remove_session(player_id_to_data):
            log_data = logssource.log_remove_session(requestutils.extract_moderator_name(), player_id_to_data)
            socketio.emit('refresh_player_messages', {'player_ids': player_ids})
            print(f'Session removed: {log_data}')
            return jsonify(
                {
                    'message': 'Session removed.',
                    'log_data': log_data
                }
            ), 200
        else:
            return jsonify({'message': 'Could not remove session.'}), 418

    return requestutils.execute_admin_request(remove_player_session_action)


@app.route('/add_player', methods=['POST'])
def add_player():
    def add_player_action():
        request_json = request.json
        player_id = request_json['player_id']
        player_name = request_json['player_name']
        character_name = request_json['character_name']
        class_name = request_json['class_name']
        leveling_rate = request_json.get('leveling_rate')
        add_player_data = AddPlayerData(
            player_id=player_id,
            player_name=player_name,
            character_name=character_name,
            class_name=class_name,
            leveling_rate=leveling_rate
        )
        if characters.add_player(add_player_data):
            log_data = logssource.log_add_player(
                moderator_name=requestutils.extract_moderator_name(),
                player_id=player_id,
                player_name=player_name,
                character_name=character_name,
                class_name=class_name
            )
            print(f'Player added: {log_data}')
            return jsonify({
                'message': 'Player added.',
                'log_data': log_data
            }), 200
        else:
            return jsonify({'message': 'Player was not added.'}), 418

    return requestutils.execute_admin_request(add_player_action)


@app.route('/add_character', methods=['POST'])
def add_character():
    def add_character_action():
        request_json = request.json
        player_id = request_json['player_id']
        character_name = request_json['character_name']
        character_level = request_json['character_level']
        classes_data_raw = request_json['classes_data']
        leveling_rate = request_json.get('leveling_rate')
        add_character_data = AddCharacterData(
            player_id=player_id,
            character_name=character_name,
            character_level=character_level,
            classes_data=list(
                map(
                    lambda class_data_json: AddCharacterDataClass(
                        class_name=class_data_json['class_name'],
                        class_level=class_data_json['class_level']
                    ),
                    classes_data_raw
                )
            ),
            leveling_rate=leveling_rate
        )
        if characters.add_character(add_character_data):
            log_data = logssource.log_add_character(
                moderator_name=requestutils.extract_moderator_name(),
                player_id=player_id,
                character_name=character_name,
                character_level=character_level,
                classes_data=classes_data_raw
            )
            print(f'Character added: {log_data}')
            return jsonify({
                'message': 'Character added.',
                'log_data': log_data
            }), 200
        else:
            return jsonify({'message': 'Character was not added.'}), 418

    return requestutils.execute_admin_request(add_character_action)


@app.route('/delete_character', methods=['POST'])
def delete_character():
    def delete_character_action():
        request_json = request.json
        player_id = request_json['player_id']
        character_name = request_json['character_name']
        if characters.delete_character(player_id, character_name):
            return jsonify({'message': 'Character deleted.'}), 200
        else:
            return jsonify({'message': 'Character was not deleted.'}), 418

    return requestutils.execute_admin_request(delete_character_action)


@app.route('/change_character_name', methods=['POST'])
def change_character_name():
    def change_character_name_action():
        request_json = request.json
        player_id = request_json['player_id']
        old_character_name = request_json['old_character_name']
        new_character_name = request_json['new_character_name']
        if characters.change_character_name(player_id, old_character_name, new_character_name):
            return jsonify({'message': 'Character name changed.'}), 200
        else:
            return jsonify({'message': 'Character name was not changed.'}), 418

    return requestutils.execute_admin_request(change_character_name_action)


@app.route('/swap_character_class_levels', methods=['POST'])
def swap_character_class_levels():
    def swap_character_class_levels_action():
        request_json = request.json
        player_id = request_json['player_id']
        character_name = request_json['character_name']
        class_to_remove_from = request_json['class_to_remove_from']
        class_to_add_to = request_json['class_to_add_to']
        if characters.swap_class_levels(
            player_id=player_id,
            character_name=character_name,
            class_to_remove_from=class_to_remove_from,
            class_to_add_to=class_to_add_to,
            number_of_swaps=1
        ):
            return jsonify({'message': 'Character class levels swapped.'}), 200
        else:
            return jsonify({'message': 'Character class levels were not swapped.'}), 418

    return requestutils.execute_admin_request(swap_character_class_levels_action)


@app.route('/calculate_class_level_swap_cost')
def calculate_class_level_swap_cost():
    def calculate_class_level_swap_cost_action(token):
        request_args = request.args
        character_name = request_args.get('character_name')
        class_to_remove_from = request_args.get('class_to_remove_from')
        class_to_add_to = (request_args.get('class_to_add_to') or '').strip()
        number_of_swaps_raw = request_args.get('number_of_swaps')
        if not character_name or not class_to_remove_from or not class_to_add_to or not number_of_swaps_raw:
            return jsonify({'message': 'Invalid arguments.'}), 417
        if len(class_to_add_to) > charactersutils.MAX_CLASS_NAME_LENGTH:
            return jsonify({'message': f'Class to add to must be at most '
                                       f'{charactersutils.MAX_CLASS_NAME_LENGTH} characters.'}), 417
        try:
            number_of_swaps = int(number_of_swaps_raw)
        except ValueError:
            return jsonify({'message': 'Invalid arguments.'}), 417
        if number_of_swaps <= 0 or number_of_swaps > charactersutils.MAX_LEVEL_CAP:
            return jsonify({'message': f'Number of swaps must be between 1 and '
                                       f'{charactersutils.MAX_LEVEL_CAP}.'}), 417
        session: Optional[Session] = authorization.get_session(token)
        if not session:
            return jsonify({'message': 'No player session for this token.'}), 417
        try:
            swap_cost = characters.calculate_class_level_swap_cost(
                player_id=session.player_session_data.player_id,
                character_name=character_name,
                class_to_remove_from=class_to_remove_from,
                class_to_add_to=class_to_add_to,
                number_of_swaps=number_of_swaps
            )
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        return jsonify({
            'cost': swap_cost.cost,
            'previous_swaps': swap_cost.previous_swaps,
            'number_of_swaps': swap_cost.number_of_swaps,
            'available_common_tokens': swap_cost.available_common_tokens,
            'has_enough_tokens': swap_cost.has_enough_tokens,
            'can_swap_levels': swap_cost.can_swap_levels
        }), 200

    return requestutils.execute_regular_request(calculate_class_level_swap_cost_action)


@app.route('/swap_own_character_class_levels', methods=['POST'])
def swap_own_character_class_levels():
    def swap_own_character_class_levels_action(token):
        request_json = request.json
        if not request_json:
            return jsonify({'message': 'Invalid or missing JSON body'}), 400
        try:
            player_id = requestutils.extract_player_id(token)
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        character_name = request_json.get('character_name')
        class_to_remove_from = request_json.get('class_to_remove_from')
        class_to_add_to = request_json.get('class_to_add_to')
        number_of_swaps = request_json.get('number_of_swaps')
        if not player_id or not character_name or not class_to_remove_from or not class_to_add_to:
            return jsonify({'message': 'Invalid arguments.'}), 417
        # A JSON body can carry any type here, so the string check has to come before stripping.
        if not isinstance(class_to_add_to, str) or not class_to_add_to.strip():
            return jsonify({'message': 'Invalid arguments.'}), 417
        class_to_add_to = class_to_add_to.strip()
        if len(class_to_add_to) > charactersutils.MAX_CLASS_NAME_LENGTH:
            return jsonify({'message': f'Class to add to must be at most '
                                       f'{charactersutils.MAX_CLASS_NAME_LENGTH} characters.'}), 417
        try:
            number_of_swaps = int(number_of_swaps)
        except (TypeError, ValueError):
            return jsonify({'message': f'Number of swaps must be between 1 and '
                                       f'{charactersutils.MAX_LEVEL_CAP}.'}), 417
        if number_of_swaps <= 0 or number_of_swaps > charactersutils.MAX_LEVEL_CAP:
            return jsonify({'message': f'Number of swaps must be between 1 and '
                                       f'{charactersutils.MAX_LEVEL_CAP}.'}), 417
        try:
            swap_result = characters.buy_class_level_swaps(
                player_id=player_id,
                character_name=character_name,
                class_to_remove_from=class_to_remove_from,
                class_to_add_to=class_to_add_to,
                number_of_swaps=number_of_swaps
            )
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        # Report an impossible swap before an unaffordable one, so the player is not quoted a price that
        # could never have bought anything.
        if not swap_result.can_swap_levels:
            return jsonify({
                'message': f"Character class levels were not swapped. {character_name} cannot give "
                           f"{number_of_swaps} level(s) from {class_to_remove_from} to {class_to_add_to}."
            }), 418
        if not swap_result.has_enough_tokens:
            return jsonify({
                'message': f"Not enough common tokens. The swap costs {swap_result.cost} and "
                           f"{swap_result.available_common_tokens} are available."
            }), 417
        total_level_swaps = swap_result.previous_swaps + swap_result.number_of_swaps
        logssource.log_class_level_swap(
            player_id=player_id,
            character_name=character_name,
            class_to_remove_from=class_to_remove_from,
            class_to_add_to=class_to_add_to,
            number_of_swaps=number_of_swaps,
            cost=swap_result.cost,
            total_level_swaps=total_level_swaps
        )
        return jsonify({
            'message': f"Swapped {number_of_swaps} level(s) from {class_to_remove_from} "
                       f"to {class_to_add_to}.",
            'cost': swap_result.cost,
            'total_level_swaps': total_level_swaps,
            'remaining_common_tokens': swap_result.available_common_tokens - swap_result.cost
        }), 200

    return requestutils.execute_regular_request(swap_own_character_class_levels_action)


@app.route('/change_player_role', methods=['POST'])
def change_player_role():
    def change_player_role_action():
        request_json = request.json
        player_id = request_json['player_id']
        new_player_role = player_role_from_name(request_json['player_role'])
        if new_player_role and characters.change_role(player_id, new_player_role):
            return jsonify({'message': 'Player role was changed.'}), 200
        else:
            return jsonify({'message': 'Player role was not changed.'}), 418

    return requestutils.execute_admin_request(change_player_role_action)


@app.route('/change_player_status', methods=['POST'])
def change_player_status():
    def change_player_status_action():
        request_json = request.json
        player_id = request_json['player_id']
        new_player_status = player_status_from_name(request_json['player_status'])
        if new_player_status and characters.change_status(player_id, new_player_status):
            return jsonify({'message': 'Player status was changed.'}), 200
        else:
            return jsonify({'message': 'Player status was not changed.'}), 418

    return requestutils.execute_admin_request(change_player_status_action)


@app.route('/add_missing_bundles', methods=['POST'])
def add_missing_bundles():
    def add_missing_bundles_action():
        request_json = request.json
        player_id = request_json.get('player_id')
        if not player_id:
            return jsonify({'message': 'Player ID not provided.'}), 417
        
        if characters.add_missing_bundles(player_id):
            return jsonify({'message': 'Missing token bundles added successfully.'}), 200
        else:
            return jsonify({'message': 'No missing token bundles to add.'}), 200
    
    return requestutils.execute_admin_request(add_missing_bundles_action)


@app.route('/add_arbitrary_tokens', methods=['POST'])
def add_arbitrary_tokens():
    def add_arbitrary_tokens_action():
        request_json = request.json
        player_id = request_json.get('player_id')
        quantity = request_json.get('quantity')
        token_rarity_string = request_json.get('token_rarity')
        token_rarity = token_rarity_from_name(token_rarity_string)
        if not token_rarity:
            return jsonify({'message': f'Invalid token rarity: {token_rarity_string}'}), 417
        if quantity <= 0:
            return jsonify({'message': 'Quantity must be a positive number'}), 417
        if not player_id:
            return jsonify({'message': 'Player ID is required'}), 417
        if characters.add_arbitrary_tokens(player_id, quantity, token_rarity):
            logssource.log_arbitrary_token_transaction(
                moderator_name=requestutils.extract_moderator_name(),
                beneficiary_player_id=player_id,
                quantity=quantity,
                token_rarity=token_rarity,
                is_subtraction=False
            )
            return jsonify(
                {'message': f'Successfully added {quantity} {token_rarity_string} tokens to player {player_id}'}
            ), 200
        else:
            return jsonify(
                {'message': f'Failed to add {quantity} {token_rarity_string} tokens to player {player_id}'}
            ), 417

    return requestutils.execute_moderator_request(add_arbitrary_tokens_action)


@app.route('/subtract_arbitrary_tokens', methods=['POST'])
def subtract_arbitrary_tokens():
    def subtract_arbitrary_tokens_action():
        request_json = request.json
        player_id = request_json.get('player_id')
        quantity = request_json.get('quantity')
        token_rarity_string = request_json.get('token_rarity')
        token_rarity = token_rarity_from_name(token_rarity_string)
        if not token_rarity:
            return jsonify({'message': f'Invalid token rarity: {token_rarity_string}'}), 417
        if quantity <= 0:
            return jsonify({'message': 'Quantity must be a positive number'}), 417
        if not player_id:
            return jsonify({'message': 'Player ID is required'}), 417
        if characters.subtract_arbitrary_tokens(player_id, quantity, token_rarity):
            logssource.log_arbitrary_token_transaction(
                moderator_name=requestutils.extract_moderator_name(),
                beneficiary_player_id=player_id,
                quantity=quantity,
                token_rarity=token_rarity,
                is_subtraction=True
            )
            return jsonify(
                {'message': f'Successfully subtracted {quantity} {token_rarity_string} tokens from player {player_id}'}
            ), 200
        else:
            return jsonify(
                {'message': f'Failed to subtract {quantity} {token_rarity_string} tokens from player {player_id}'}
            ), 417

    return requestutils.execute_moderator_request(subtract_arbitrary_tokens_action)


@app.route('/add_to_inventory', methods=['POST'])
def add_to_inventory():
    def add_to_inventory_action():
        request_json = request.json
        player_id = request_json.get('player_id')
        item_name = request_json.get('item_name')
        item_rarity = request_json.get('item_rarity')
        item_rarity_level = request_json.get('item_rarity_level')
        sellable = request_json.get('sellable', False)

        if not player_id:
            return jsonify({'message': 'Player ID is required'}), 417
        if not item_name:
            return jsonify({'message': 'Item name is required'}), 417
        if not item_rarity:
            return jsonify({'message': 'Item rarity is required'}), 417
        if not item_rarity_level:
            return jsonify({'message': 'Item rarity level is required'}), 417

        if characters.add_dummy_item_to_inventory(
            player_id=player_id,
            item_name=item_name,
            item_rarity=item_rarity,
            item_rarity_level=item_rarity_level,
            sellable=sellable
        ):
            log_data = logssource.log_add_to_inventory(
                moderator_name=requestutils.extract_moderator_name(),
                player_id=player_id,
                item_name=item_name,
                item_rarity=item_rarity,
                item_rarity_level=item_rarity_level,
                sellable=sellable
            )
            print(f'Item added to inventory: {log_data}')
            return jsonify({
                'message': f'Successfully added {item_name} to player {player_id} inventory',
                'log_data': log_data
            }), 200
        else:
            return jsonify({
                'message': f'Failed to add {item_name} to player {player_id} inventory'
            }), 417

    return requestutils.execute_moderator_request(add_to_inventory_action)


@app.route('/update_character_status', methods=['POST'])
def update_character_status():
    def update_character_status_action(token):
        request_json = request.json
        if not request_json:
            return {'message': 'Invalid or missing JSON body'}, 400
        try:
            player_id = requestutils.extract_player_id(token)
        except ValueError as error:
            return {'message': str(error)}, 401
        character_name = request_json.get('character_name')
        if not character_name:
            return {'message': 'Character name is required'}, 400
        new_status = request_json.get('new_status')
        if not new_status:
            return {'message': 'New status value is required'}, 400
        try:
            if characters.update_character_status(
                player_id=player_id,
                character_name=character_name,
                status=new_status.lower()
            ):
                return {'message': 'Character status change was successful'}, 200
            else:
                return {'message': f"Character status change failed for character='{character_name}', "
                                   f"new_status='{new_status}'"}, 422
        except ValueError as error:
            return {'message': str(error)}, 422

    return requestutils.execute_regular_request(update_character_status_action)


@app.route('/sessions_to_next_level', methods=['GET'])
def sessions_to_next_level():
    def sessions_to_next_level_action(token):
        current_levels_raw = request.args.getlist('current_levels')
        leveling_rate_raw = request.args.get('leveling_rate')
        if not current_levels_raw or leveling_rate_raw is None:
            return jsonify({'message': 'Invalid arguments.'}), 417
        try:
            unique_levels = {int(level_raw) for level_raw in current_levels_raw}
            leveling_rate = float(leveling_rate_raw)
        except ValueError:
            return jsonify({'message': 'Invalid arguments.'}), 417
        result = {str(level): utils.sessions_to_next_level(level, leveling_rate) for level in unique_levels}
        return jsonify({'sessions_to_next_level': result}), 200

    return requestutils.execute_regular_request(sessions_to_next_level_action)
