from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from source import staticshopsource


@app.route('/get_static_shop_item', methods=['GET'])
def get_static_shop_item():
    def get_static_shop_item_action(token):
        item_id = request.args.get('item_id', '')
        if not item_id:
            return jsonify({'message': 'item_id not provided.'}), 417
        try:
            permitted_roles_data = staticshopsource.get_static_shop_item(item_id)
            return jsonify(permitted_roles_data), 200
        except KeyError:
            return jsonify({'message': f"No item found for id {item_id}."}), 404
    return requestutils.execute_regular_request(get_static_shop_item_action)


@app.route('/update_in_static_shop', methods=['POST'])
def update_in_static_shop():
    def update_in_static_shop_action():
        request_json = request.json
        static_shop_data = request_json.get('static_shop_data')
        if static_shop_data is None:
            return jsonify({'message': 'Static shop update data not provided.'}), 417
        staticshopsource.update_in_static_shop(static_shop_data)
        return jsonify({'message': 'Static updated successfully.'}), 200
    return requestutils.execute_admin_request(update_in_static_shop_action)
