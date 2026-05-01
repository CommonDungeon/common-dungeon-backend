from flask import request, jsonify
from request import requestutils
from request.flaskbase import app
from typing import Optional
from model.session import Session
from controller import authorization, characters, magicshop


@app.route('/sell_item_from_inventory', methods=['POST'])
def sell_item_from_inventory():
    def sell_item_from_inventory_action(token):
        player_id = requestutils.extract_player_id(token)
        item_index = request.json['item_index']
        item_sold = len(characters.refund_item_by_index(player_id, int(item_index))) > 0
        if item_sold:
            return jsonify({'message': 'Item sold.'}), 200
        else:
            return jsonify({'message': 'Could not sell item.'}), 418

    return requestutils.execute_regular_request(sell_item_from_inventory_action)


@app.route('/sell_item_by_rarity', methods=['POST'])
def sell_item_by_rarity():
    def sell_item_by_rarity_action(token):
        request_json = request.json
        player_id = request_json['player_id']
        rarity = request_json['rarity']
        rarity_level = request_json['rarity_level']
        if magicshop.refund_item(player_id, rarity, rarity_level):
            return jsonify({'message': 'Item sold.'}), 200
        else:
            return jsonify({'message': 'Could not sell item.'}), 418

    return requestutils.execute_moderator_request(sell_item_by_rarity_action)


@app.route('/delete_item_from_inventory', methods=['POST'])
def delete_item_from_inventory():
    def delete_item_from_inventory_action(token):
        player_id = requestutils.extract_player_id(token)
        item_index = request.json['item_index']
        if characters.remove_item_by_index(player_id, int(item_index)):
            return jsonify({'message': 'Item deleted.'}), 200
        else:
            return jsonify({'message': 'Could not delete item.'}), 418

    return requestutils.execute_regular_request(delete_item_from_inventory_action)


@app.route('/set_item_current_holder', methods=['POST'])
def set_item_current_holder():
    def set_item_current_holder_action(token):
        player_id = requestutils.extract_player_id(token)
        item_index = request.json['item_index']
        holder_name = request.json['holder_name']
        if holder_name is None or len(holder_name) > 1000:
            return jsonify({'message': 'Invalid holder name length. Must not be more than 1000 characters.'}), 422
        try:
            characters.set_item_current_holder(player_id, int(item_index), holder_name)
            return jsonify({'message': 'Item holder updated.'}), 200
        except ValueError as e:
            return jsonify({'message': str(e)}), 418

    return requestutils.execute_regular_request(set_item_current_holder_action)
