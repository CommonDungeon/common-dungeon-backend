from request.flaskbase import app
from source import magicshopsource
from flask import request, jsonify


@app.route('/magic_shop_items', methods=['GET'])
def get_magic_shop_items():
    return jsonify(magicshopsource.get_magic_shop_items())


@app.route('/set_items_in_magic_shop', methods=['POST'])
def set_magic_shot_items():
    magicshopsource.set_in_magic_shop(request.json)
    return "Items added."
