from request.flaskbase import app
from request import requestutils
from source import magicshopsource
from provider import itemsprovider
from flask import request, jsonify
from controller import staticshop
from util import utils
from source import sourcefields


@app.route('/static_shop_items', methods=['GET'])
def get_static_shop_items():
    def get_static_shop_items_action(token):
        minor_items_data = itemsprovider.get_all_minor_items_data()
        for item in minor_items_data:
            item['price_in_tokens'] = utils.tokens_per_rarity_number(
                #  TODO: move these to somewhere more appropriate (source/provider)
                rarity=item[sourcefields.ITEM_FIELD_RARITY],
                rarity_level=item[sourcefields.ITEM_FIELD_RARITY_LEVEL]
            )
        return jsonify(minor_items_data), 200

    return requestutils.execute_regular_request(get_static_shop_items_action)


@app.route('/buy_static_shop_item', methods=['POST'])
def buy_static_shop_item():
    def buy_static_shop_item_action(token):
        player_id = requestutils.extract_player_id(token)
        item_name = request.json['item_name']
        item = itemsprovider.get_minor_item_by_name(item_name)
        if staticshop.sell_item(player_id, staticshop.item_to_shop_item(item)):
            return jsonify({'message': f'{item_name} bought successfully.'}), 200
        return jsonify({'message': f'{item_name} could not be sold.'}), 417

    return requestutils.execute_regular_request(buy_static_shop_item_action)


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
