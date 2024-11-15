from request.flaskbase import app
from model.addsessiondata import AddSessionData
from controller import characters
from flask import request, jsonify
from request import requestutils
from controller import authorization


@app.route('/add_player_session', methods=['POST'])
def add_player_session():
    token = requestutils.extract_token()
    if token and requestutils.check_token(token) and authorization.is_admin(token):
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
    else:
        return jsonify({'message': 'Unauthorized request.'}), 401
