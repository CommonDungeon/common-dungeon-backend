from request.flaskbase import app
from flask import jsonify
from request import requestutils
from source import itemssource


@app.route('/get_all_items', methods=['GET'])
def get_all_items():
    def get_all_items_action(token):
        items = itemssource.get_all_items()
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_all_items_action)


@app.route('/get_all_minor_items', methods=['GET'])
def get_all_minor_items():
    def get_all_minor_items_action(token):
        items = itemssource.get_all_minor_items()
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_all_minor_items_action)


@app.route('/get_all_static_shop_items', methods=['GET'])
def get_all_static_shop_items():
    def get_all_static_shop_items_action(token):
        items = itemssource.get_all_always_available_items()
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_all_static_shop_items_action)


@app.route('/get_all_major_items', methods=['GET'])
def get_all_major_items():
    def get_all_major_items_action(token):
        items = itemssource.get_all_major_items()
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_all_major_items_action)