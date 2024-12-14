from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from provider import channelsprovider


@app.route('/get_characters_info_channel_id', methods=['GET'])
def get_characters_info_channel_id():
    def get_characters_info_channel_id_action():
        return jsonify({'channel_id': channelsprovider.get_characters_info_channel_id()}), 200

    return requestutils.execute_admin_request(get_characters_info_channel_id_action)


@app.route('/set_player_message_id', methods=['POST'])
def set_player_message_id():
    def set_player_message_id_action():
        request_json = request.json
        channelsprovider.set_player_message_id(
            player_id=request_json['player_id'],
            message_id=request_json['message_id']
        )
        return jsonify({'message': 'Player message ID was set.'}), 200

    return requestutils.execute_admin_request(set_player_message_id_action)
