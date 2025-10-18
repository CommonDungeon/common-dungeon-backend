from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from provider import channelsprovider


@app.route('/initialize_shop_channel', methods=['POST'])
def initialize_shop_channel():
    def initialize_shop_channel_action():
        request_json = request.json
        channelsprovider.initialize_shop_channel(
            channel_id=request_json['channel_id']
        )
        return jsonify({'message': 'Initialized shop channel.'}), 200

    return requestutils.execute_admin_request(initialize_shop_channel_action)


@app.route('/initialize_characters_channel', methods=['POST'])
def initialize_characters_channel():
    def initialize_characters_channel_action():
        request_json = request.json
        channelsprovider.initialize_characters_channel(
            channel_id=request_json['channel_id']
        )
        return jsonify({'message': 'Initialized characters channel.'}), 200

    return requestutils.execute_admin_request(initialize_characters_channel_action)


@app.route('/initialize_characters_forum_channel', methods=['POST'])
def initialize_characters_forum_channel():
    def initialize_characters_forum_channel_action():
        request_json = request.json
        channelsprovider.initialize_characters_forum_channel(
            channel_id=request_json['channel_id']
        )
        return jsonify({'message': 'Initialized characters forum channel.'}), 200

    return requestutils.execute_admin_request(initialize_characters_forum_channel_action)


@app.route('/initialize_static_shop_channel', methods=['POST'])
def initialize_static_shop_channel():
    def initialize_static_shop_channel_action():
        request_json = request.json
        channelsprovider.initialize_static_shop_channel(
            channel_id=request_json['channel_id']
        )
        return jsonify({'message': 'Initialized static shop channel.'}), 200

    return requestutils.execute_admin_request(initialize_static_shop_channel_action)


@app.route('/get_characters_info_channel_id', methods=['GET'])
def get_characters_info_channel_id():
    def get_characters_info_channel_id_action():
        return jsonify({'channel_id': channelsprovider.get_characters_info_channel_id()}), 200

    return requestutils.execute_admin_request(get_characters_info_channel_id_action)


@app.route('/get_characters_forum_channel_id', methods=['GET'])
def get_characters_forum_channel_id():
    def get_characters_forum_channel_id_action():
        return jsonify({'channel_id': channelsprovider.get_characters_forum_channel_id()}), 200

    return requestutils.execute_admin_request(get_characters_forum_channel_id_action)


@app.route('/get_shop_channel_id', methods=['GET'])
def get_shop_channel_id():
    def get_shop_channel_id_action():
        return jsonify({'channel_id': channelsprovider.get_shop_channel_id()}), 200

    return requestutils.execute_admin_request(get_shop_channel_id_action)


@app.route('/get_static_shop_channel_id', methods=['GET'])
def get_static_shop_channel_id():
    def get_static_shop_channel_id_action():
        return jsonify({'channel_id': channelsprovider.get_static_shop_channel_id()}), 200

    return requestutils.execute_admin_request(get_static_shop_channel_id_action)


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


@app.route('/set_shop_message_id', methods=['POST'])
def set_shop_message_id():
    def set_shop_message_id_action():
        request_json = request.json
        channelsprovider.set_shop_message_id(
            message_id=request_json['message_id']
        )
        return jsonify({'message': 'Shop message ID was set.'}), 200

    return requestutils.execute_admin_request(set_shop_message_id_action)


@app.route('/get_shop_message_id', methods=['GET'])
def get_shop_message_id():
    def get_shop_message_id_action():
        return jsonify({'message_id': channelsprovider.get_shop_message_id()}), 200

    return requestutils.execute_admin_request(get_shop_message_id_action)


@app.route('/get_player_message_id', methods=['GET'])
def get_player_message_id():
    def get_player_message_id_action():
        return jsonify({'message_id': channelsprovider.get_player_message_id(player_id=request.json['player_id'])}), 200

    return requestutils.execute_admin_request(get_player_message_id_action)


@app.route('/delete_player_message_id', methods=['POST'])
def delete_player_message_id():
    def delete_player_message_id_action():
        request_json = request.json
        channelsprovider.delete_player_message_id(
            player_id=request_json['player_id']
        )
        return jsonify({'message': 'Player message ID was deleted.'}), 200

    return requestutils.execute_admin_request(delete_player_message_id_action)
