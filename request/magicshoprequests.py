from request.flaskbase import app
from request import requestutils
from source import magicshopsource
from flask import request, jsonify


@app.route('/magic_shop_items', methods=['GET'])
def get_magic_shop_items():
    def get_magic_shop_items_action(token):
        return jsonify(magicshopsource.get_magic_shop_items())

    return requestutils.execute_regular_request(get_magic_shop_items_action)


@app.route('/set_items_in_magic_shop', methods=['POST'])
def set_magic_shot_items():
    def set_magic_shot_items_action():
        magicshopsource.set_in_magic_shop(request.json)
        return "Items added."

    return requestutils.execute_admin_request(set_magic_shot_items_action)
