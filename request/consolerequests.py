from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from source import consolesource


@app.route('/set_inventory_console_message_id', methods=['POST'])
def set_inventory_console_message_id():
    def set_inventory_console_message_id_action():
        request_json = request.json
        message_id = request_json.get('message_id')
        channel_id = request_json.get('channel_id')
        if message_id is None or channel_id is None:
            return jsonify({'message': 'Message ID or Channel ID not provided.'}), 417
        consolesource.set_inventory_console_message_id(message_id, channel_id)
        return jsonify({'message': 'Inventory console message ID set.'}), 200

    return requestutils.execute_admin_request(set_inventory_console_message_id_action)


@app.route('/get_inventory_console_message_id', methods=['GET'])
def get_inventory_console_message_id():
    def get_inventory_console_message_id_action():
        message_id = consolesource.get_inventory_console_message_id()
        if message_id is None:
            return jsonify({'message': 'No inventory console message id found.'}), 404
        return jsonify({'message_id': message_id}), 200

    return requestutils.execute_admin_request(get_inventory_console_message_id_action)


@app.route('/get_inventory_console_channel_id', methods=['GET'])
def get_inventory_console_channel_id():
    def get_inventory_console_channel_id_action():
        channel_id = consolesource.get_inventory_console_channel_id()
        if channel_id is None:
            return jsonify({'message': 'No inventory console channel id found.'}), 404
        return jsonify({'channel_id': channel_id}), 200

    return requestutils.execute_admin_request(get_inventory_console_channel_id_action)


@app.route('/set_reserved_items_console_message_id', methods=['POST'])
def set_reserved_items_console_message_id():
    def set_reserved_items_console_message_id_action():
        request_json = request.json
        message_id = request_json.get('message_id')
        channel_id = request_json.get('channel_id')
        if message_id is None or channel_id is None:
            return jsonify({'message': 'Message ID or Channel ID not provided.'}), 417
        consolesource.set_reserved_items_console_message_id(message_id, channel_id)
        return jsonify({'message': 'Reserved items console message ID set.'}), 200

    return requestutils.execute_admin_request(set_reserved_items_console_message_id_action)


@app.route('/get_reserved_items_console_message_id', methods=['GET'])
def get_reserved_items_console_message_id():
    def get_reserved_items_console_message_id_action():
        message_id = consolesource.get_reserved_items_console_message_id()
        if message_id is None:
            return jsonify({'message': 'No reserved items console message id found.'}), 404
        return jsonify({'message_id': message_id}), 200

    return requestutils.execute_admin_request(get_reserved_items_console_message_id_action)


@app.route('/get_reserved_items_console_channel_id', methods=['GET'])
def get_reserved_items_console_channel_id():
    def get_reserved_items_console_channel_id_action():
        channel_id = consolesource.get_reserved_items_console_channel_id()
        if channel_id is None:
            return jsonify({'message': 'No reserved items console channel id found.'}), 404
        return jsonify({'channel_id': channel_id}), 200

    return requestutils.execute_admin_request(get_reserved_items_console_channel_id_action)


@app.route('/set_shop_generate_console_message_id', methods=['POST'])
def set_shop_generate_console_message_id():
    def set_shop_generate_console_message_id_action():
        request_json = request.json
        message_id = request_json.get('message_id')
        channel_id = request_json.get('channel_id')
        if message_id is None or channel_id is None:
            return jsonify({'message': 'Message ID or Channel ID not provided.'}), 417
        consolesource.set_shop_generate_console_message_id(message_id, channel_id)
        return jsonify({'message': 'Shop generate console message ID set.'}), 200

    return requestutils.execute_admin_request(set_shop_generate_console_message_id_action)


@app.route('/get_shop_generate_console_message_id', methods=['GET'])
def get_shop_generate_console_message_id():
    def get_shop_generate_console_message_id_action():
        message_id = consolesource.get_shop_generate_console_message_id()
        if message_id is None:
            return jsonify({'message': 'No shop generate console message id found.'}), 404
        return jsonify({'message_id': message_id}), 200

    return requestutils.execute_admin_request(get_shop_generate_console_message_id_action)


@app.route('/get_shop_generate_console_channel_id', methods=['GET'])
def get_shop_generate_console_channel_id():
    def get_shop_generate_console_channel_id_action():
        channel_id = consolesource.get_shop_generate_console_channel_id()
        if channel_id is None:
            return jsonify({'message': 'No shop generate console channel id found.'}), 404
        return jsonify({'channel_id': channel_id}), 200

    return requestutils.execute_admin_request(get_shop_generate_console_channel_id_action)


@app.route('/set_character_status_console_message_id', methods=['POST'])
def set_character_status_console_message_id():
    def set_character_status_console_message_id_action():
        request_json = request.json
        message_id = request_json.get('message_id')
        channel_id = request_json.get('channel_id')
        if message_id is None or channel_id is None:
            return jsonify({'message': 'Message ID or Channel ID not provided.'}), 417
        consolesource.set_character_status_console_message_id(message_id, channel_id)
        return jsonify({'message': 'Character status console message ID set.'}), 200

    return requestutils.execute_admin_request(set_character_status_console_message_id_action)


@app.route('/get_character_status_console_message_id', methods=['GET'])
def get_character_status_console_message_id():
    def get_character_status_console_message_id_action():
        message_id = consolesource.get_character_status_console_message_id()
        if message_id is None:
            return jsonify({'message': 'No character status console message id found.'}), 404
        return jsonify({'message_id': message_id}), 200

    return requestutils.execute_admin_request(get_character_status_console_message_id_action)


@app.route('/get_character_status_console_channel_id', methods=['GET'])
def get_character_status_console_channel_id():
    def get_character_status_console_channel_id_action():
        channel_id = consolesource.get_character_status_console_channel_id()
        if channel_id is None:
            return jsonify({'message': 'No character status console channel id found.'}), 404
        return jsonify({'channel_id': channel_id}), 200

    return requestutils.execute_admin_request(get_character_status_console_channel_id_action)
