from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from source import rolepermissionssourse


@app.route('/get_permitted_roles', methods=['GET'])
def get_permitted_roles():
    def get_permitted_roles_action(token):
        action_name = request.args.get('action_name', '')
        if not action_name:
            return jsonify({'message': 'action_name not provided.'}), 417
        try:
            permitted_roles_data = rolepermissionssourse.get_permitted_roles(action_name)
            return jsonify(permitted_roles_data), 200
        except KeyError:
            return jsonify({'message': f"No post found for action name {action_name}."}), 404
    return requestutils.execute_regular_request(get_permitted_roles_action)


@app.route('/update_permitted_roles', methods=['POST'])
def update_permitted_roles():
    def update_permitted_roles_action():
        request_json = request.json
        action_name = request_json.get('action_name')
        roles = request_json.get('roles')
        if action_name is None or roles is None:
            return jsonify({'message': 'Permitted roles update data not provided.'}), 417
        rolepermissionssourse.update_permitted_roles(action_name, roles)
        return jsonify({'message': 'Permitted roles updated successfully.'}), 200
    return requestutils.execute_admin_request(update_permitted_roles_action)
