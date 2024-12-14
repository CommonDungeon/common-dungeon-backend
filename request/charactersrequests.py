from request.flaskbase import app
from model.addsessiondata import AddSessionData
from model.addplayerdata import AddPlayerData
from controller import characters
from flask import request, jsonify
from request import requestutils
from controller import authorization


@app.route('/add_player_session', methods=['POST'])
def add_player_session():
    def add_player_session_action():
        request_json = request.json
        player_id_to_data = dict()
        for player_data in request_json:
            player_id_to_data[player_data['player_id']] = AddSessionData(
                player_id=player_data['player_id'],
                character_name=player_data['character_name'],
                class_name=player_data['class_name'],
                is_dm=player_data['is_dm']
            )
        if characters.add_session(player_id_to_data):
            return jsonify({'message': 'Session added.'}), 200
        else:
            return jsonify({'message': 'Could not add session.'}), 418

    return execute_admin_request(add_player_session_action)


@app.route('/remove_player_session', methods=['POST'])
def remove_player_session():
    def remove_player_session_action():
        request_json = request.json
        player_id_to_data = dict()
        for player_data in request_json:
            player_id_to_data[player_data['player_id']] = AddSessionData(
                player_id=player_data['player_id'],
                character_name=player_data['character_name'],
                class_name=player_data['class_name'],
                is_dm=player_data['is_dm']
            )
        if characters.remove_session(player_id_to_data):
            return jsonify({'message': 'Session removed.'}), 200
        else:
            return jsonify({'message': 'Could not remove session.'}), 418

    return execute_admin_request(remove_player_session_action)


@app.route('/add_player', methods=['POST'])
def add_player():
    def add_player_action():
        request_json = request.json
        add_player_data = AddPlayerData(
            player_id=request_json['player_id'],
            player_name=request_json['player_name'],
            character_name=request_json['character_name'],
            class_name=request_json['class_name']
        )
        if characters.add_player(add_player_data):
            return jsonify({'message': 'Player added.'}), 200
        else:
            return jsonify({'message': 'Player was not added.'}), 418

    return execute_admin_request(add_player_action)


def execute_admin_request(action):
    token = requestutils.extract_token()
    if token and requestutils.check_token(token) and authorization.is_admin(token):
        return action()
    else:
        return jsonify({'message': 'Unauthorized request.'}), 401
