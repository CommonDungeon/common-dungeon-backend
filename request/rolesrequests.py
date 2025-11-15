from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from provider import rolesprovider


@app.route('/set_role_id', methods=['POST'])
def set_role_id():
    def set_role_id_action():
        request_json = request.json
        rolesprovider.set_role_id(
            role_name=request_json['role_name'],
            role_id=request_json['role_id']
        )
        return jsonify({'message': 'Role ID was set.'}), 200

    return requestutils.execute_admin_request(set_role_id_action)


@app.route('/get_role_id', methods=['GET'])
def get_role_id():
    def get_role_id_action():
        role_name = request.args.get('role_name')
        role_id = rolesprovider.get_role_id(role_name)
        if role_id is None:
            return jsonify({'error': 'Role not found'}), 404
        return jsonify({'role_id': role_id}), 200

    return requestutils.execute_admin_request(get_role_id_action)


@app.route('/delete_role_id', methods=['POST'])
def delete_role_id():
    def delete_role_id_action():
        request_json = request.json
        rolesprovider.delete_role_id(
            role_name=request_json['role_name']
        )
        return jsonify({'message': 'Role ID was deleted.'}), 200

    return requestutils.execute_admin_request(delete_role_id_action)
