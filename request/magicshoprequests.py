from request.flaskbase import app
from request import requestutils
from source import magicshopsource
from provider import itemsprovider
from flask import request, jsonify
from controller import staticshop, magicshop
from util import utils
from source import sourcefields
from werkzeug.exceptions import Conflict


def _get_price_in_tokens(item: dict) -> int:
    return utils.tokens_per_rarity_number(
        #  TODO: move these to somewhere more appropriate (source/provider)
        rarity=item[sourcefields.ITEM_FIELD_RARITY],
        rarity_level=item[sourcefields.ITEM_FIELD_RARITY_LEVEL]
    )


@app.route('/get_magic_shop_last_date')
def get_magic_shop_last_date():
    def get_magic_shop_last_date_action():
        last_date = magicshopsource.get_magic_shop_last_date()
        return jsonify({'magic_shop_last_date': -1 if not last_date else last_date}), 200

    return requestutils.execute_admin_request(get_magic_shop_last_date_action)


@app.route('/static_shop_items', methods=['GET'])
def get_static_shop_items():
    def get_static_shop_items_action(token):
        static_shop_items_data = itemsprovider.get_static_shop_items()
        for item in static_shop_items_data:
            item['price_in_tokens'] = _get_price_in_tokens(item)
        return jsonify(static_shop_items_data), 200

    return requestutils.execute_regular_request(get_static_shop_items_action)


@app.route('/buy_static_shop_item', methods=['POST'])
def buy_static_shop_item():
    def buy_static_shop_item_action(token):
        player_id = requestutils.extract_player_id(token)
        item_name = request.json['item_name']
        variant = request.json.get('variant')
        item = itemsprovider.get_static_shop_item_by_name(item_name)
        if item is None:
            return jsonify({'message': f"The static shop doesn't sell {item_name}."}), 404
        if staticshop.sell_item(player_id, staticshop.item_to_shop_item(item, variant=variant)):
            return jsonify({'message': f'{item_name} bought successfully.'}), 200
        return jsonify({'message': f'{item_name} could not be sold.'}), 417

    return requestutils.execute_regular_request(buy_static_shop_item_action)


@app.route('/get_magic_shop_items', methods=['GET'])
def get_magic_shop_items():
    def get_magic_shop_items_action(token):
        items = magicshopsource.get_magic_shop_items() or []
        for item in items:
            try:
                item['price_in_tokens'] = _get_price_in_tokens(item)
            except Exception:
                # The Discord bot reads the shop too, and must still get it when one entry has no valid rarity.
                item['price_in_tokens'] = None
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_magic_shop_items_action)


@app.route('/generate_magic_shop', methods=['POST'])
def generate_magic_shop():
    def generate_magic_shop_action():
        character_levels_csv = request.json.get('character_levels_csv')
        if not character_levels_csv:
            return jsonify({'message': 'character_levels_csv not provided.'}), 417
        magic_shop_string = magicshop.generate_new_magic_shop(character_levels_csv)
        return jsonify({'magic_shop_string': magic_shop_string}), 200
    return requestutils.execute_admin_request(generate_magic_shop_action)


@app.route('/buy_magic_shop_item_by_index', methods=['POST'])
def buy_magic_shop_item_by_index():
    def buy_magic_shop_item_by_index_action(token):
        player_id = requestutils.extract_player_id(token)
        item_index = request.json['item_index']
        item_name = request.json.get('item_name')
        variant = request.json.get('variant')
        try:
            result = magicshop.sell_item(player_id, item_index, item_name=item_name, variant=variant)
        except Conflict as error:
            return jsonify({'message': error.description}), 409
        if result:
            return jsonify({'sold_item_name': result}), 200
        return jsonify({'message': 'Item could not be sold.'}), 417

    return requestutils.execute_regular_request(buy_magic_shop_item_by_index_action)


@app.route('/set_in_magic_shop', methods=['POST'])
def set_in_magic_shop():
    def set_in_magic_shop_action():
        request_json = request.json
        items = request_json.get('items')
        if items is None:
            return jsonify({'message': 'Items not provided.'}), 417
        magicshopsource.set_in_magic_shop(items)
        return jsonify({'message': 'Magic shop items updated.'}), 200
    return requestutils.execute_admin_request(set_in_magic_shop_action)
