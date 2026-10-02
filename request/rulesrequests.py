from typing import Optional
from flask import request, jsonify
from model.nodetype import NodeType
from request import requestutils
from request.flaskbase import app, socketio
from source import treesource, logssource
from source.sourcefields import NODE_FIELD_ID, NODE_FIELD_NAME

# The rules document lives in the Element Tree (source/treesource.py). Every node is
# treated as a rule while NodeType.Rule is the only node type; adding a second type
# means filtering by type here.

# SQLite integers are signed 64-bit. A larger id makes the driver raise instead of
# simply matching nothing.
MAX_RULE_ID = 2 ** 63 - 1

# In characters as len() counts them: code points, so an emoji counts 1 here but 2 in
# JavaScript's .length. The name is counted after trimming, as treesource stores it.
MAX_RULE_NAME_LENGTH = 100
MAX_RULE_BODY_LENGTH = 3000

# Checked on the raw bytes before the JSON is parsed, so it cannot count characters; it
# only refuses what cannot be a valid edit. At worst a character costs 12 bytes of JSON,
# an emoji escaped as a surrogate pair (json.dumps does this by default), so a name and
# body at their limits take about 37 KB.
MAX_RULE_REQUEST_BYTES = 64 * 1024


def _parse_rule_id(raw_rule_id) -> Optional[int]:
    """A rule id from a JSON body or a query string, or None when it isn't one."""
    if isinstance(raw_rule_id, bool) or not isinstance(raw_rule_id, (int, str)):
        return None
    try:
        rule_id = int(raw_rule_id)
    except ValueError:
        return None
    return rule_id if 0 < rule_id <= MAX_RULE_ID else None


def _editor_id():
    """The caller's player id, recorded as the rule's last editor. None for a bot call
    that names no player_id. Raises ValueError when the body names someone else."""
    return requestutils.extract_player_id(requestutils.extract_token())


def _execute_rule_edit(action):
    # Set before anything reads the body: Werkzeug checks the limit when the body is
    # first read, and answers 413 instead of parsing it.
    request.max_content_length = MAX_RULE_REQUEST_BYTES
    return requestutils.execute_moderator_request(action)


def _emit_refresh_rules(rule_ids: list[int]):
    # Only ever called after treesource has returned, so never inside a session_scope.
    socketio.emit('refresh_rules', {'rule_ids': rule_ids})


@app.route('/get_rules_outline', methods=['GET'])
def get_rules_outline():
    def get_rules_outline_action(token):
        return jsonify(treesource.get_tree_outline()), 200
    return requestutils.execute_regular_request(get_rules_outline_action)


@app.route('/get_rules', methods=['GET'])
def get_rules():
    def get_rules_action(token):
        return jsonify(treesource.get_tree()), 200
    return requestutils.execute_regular_request(get_rules_action)


@app.route('/get_rule', methods=['GET'])
def get_rule():
    def get_rule_action(token):
        rule_id = _parse_rule_id(request.args.get('rule_id'))
        if rule_id is None:
            return jsonify({'message': 'A valid rule_id was not provided.'}), 417
        rule = treesource.get_node(rule_id)
        if rule is None:
            return jsonify({'message': f"No rule found for id {rule_id}."}), 404
        rule['breadcrumbs'] = treesource.get_ancestors(rule_id)
        return jsonify(rule), 200
    return requestutils.execute_regular_request(get_rule_action)


@app.route('/add_rule', methods=['POST'])
def add_rule():
    def add_rule_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        name = request_json.get('name')
        raw_parent_id = request_json.get('parent_id')
        parent_id = _parse_rule_id(raw_parent_id)
        body = request_json.get('body')
        if not isinstance(name, str):
            return jsonify({'message': 'name must be provided as a string.'}), 417
        if raw_parent_id is not None and parent_id is None:
            return jsonify({'message': 'parent_id must be a rule id, or null for the top level.'}), 417
        if body is not None and not isinstance(body, str):
            return jsonify({'message': 'body must be a string.'}), 417
        if len(name.strip()) > MAX_RULE_NAME_LENGTH:
            return jsonify({'message': f"name must not be longer than {MAX_RULE_NAME_LENGTH} characters."}), 422
        if body is not None and len(body) > MAX_RULE_BODY_LENGTH:
            return jsonify({'message': f"body must not be longer than {MAX_RULE_BODY_LENGTH} characters."}), 422
        try:
            editor_id = _editor_id()
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        try:
            rule = treesource.add_node(NodeType.Rule, name, parent_id=parent_id, body=body, created_by=editor_id)
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        _emit_refresh_rules([rule[NODE_FIELD_ID]])
        return jsonify(rule), 200
    return _execute_rule_edit(add_rule_action)


@app.route('/change_rule_name', methods=['POST'])
def change_rule_name():
    def change_rule_name_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        rule_id = _parse_rule_id(request_json.get('rule_id'))
        name = request_json.get('name')
        if rule_id is None:
            return jsonify({'message': 'A valid rule_id was not provided.'}), 417
        if not isinstance(name, str):
            return jsonify({'message': 'name must be provided as a string.'}), 417
        if len(name.strip()) > MAX_RULE_NAME_LENGTH:
            return jsonify({'message': f"name must not be longer than {MAX_RULE_NAME_LENGTH} characters."}), 422
        try:
            editor_id = _editor_id()
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        try:
            rule = treesource.update_node(rule_id, name, last_modified_by=editor_id)
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        if rule is None:
            return jsonify({'message': f"No rule found for id {rule_id}."}), 404
        _emit_refresh_rules([rule_id])
        return jsonify(rule), 200
    return _execute_rule_edit(change_rule_name_action)


@app.route('/update_rule_body', methods=['POST'])
def update_rule_body():
    def update_rule_body_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        rule_id = _parse_rule_id(request_json.get('rule_id'))
        body = request_json.get('body')
        if rule_id is None:
            return jsonify({'message': 'A valid rule_id was not provided.'}), 417
        # Required, so a client that forgot the key can't blank the rule by accident.
        if not isinstance(body, str):
            return jsonify({'message': 'body must be provided as a string. Send "" to clear it.'}), 417
        if len(body) > MAX_RULE_BODY_LENGTH:
            return jsonify({'message': f"body must not be longer than {MAX_RULE_BODY_LENGTH} characters."}), 422
        try:
            editor_id = _editor_id()
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        try:
            rule = treesource.update_rule_body(rule_id, body, last_modified_by=editor_id)
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        if rule is None:
            return jsonify({'message': f"No rule found for id {rule_id}."}), 404
        _emit_refresh_rules([rule_id])
        return jsonify(rule), 200
    return _execute_rule_edit(update_rule_body_action)


@app.route('/move_rule', methods=['POST'])
def move_rule():
    def move_rule_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        rule_id = _parse_rule_id(request_json.get('rule_id'))
        if rule_id is None:
            return jsonify({'message': 'A valid rule_id was not provided.'}), 417
        # Required even though null is allowed: a missing key must not mean "move to the top level".
        if 'parent_id' not in request_json:
            return jsonify({'message': 'parent_id was not provided. Send null for the top level.'}), 417
        raw_parent_id = request_json['parent_id']
        parent_id = _parse_rule_id(raw_parent_id)
        if raw_parent_id is not None and parent_id is None:
            return jsonify({'message': 'parent_id must be a rule id, or null for the top level.'}), 417
        try:
            editor_id = _editor_id()
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        try:
            rule = treesource.move_node(rule_id, parent_id, last_modified_by=editor_id)
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        if rule is None:
            return jsonify({'message': f"No rule found for id {rule_id}."}), 404
        _emit_refresh_rules([rule_id])
        return jsonify(rule), 200
    return _execute_rule_edit(move_rule_action)


@app.route('/reorder_rules', methods=['POST'])
def reorder_rules():
    def reorder_rules_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        if 'parent_id' not in request_json:
            return jsonify({'message': 'parent_id was not provided. Send null for the top level.'}), 417
        raw_parent_id = request_json['parent_id']
        parent_id = _parse_rule_id(raw_parent_id)
        if raw_parent_id is not None and parent_id is None:
            return jsonify({'message': 'parent_id must be a rule id, or null for the top level.'}), 417
        raw_rule_ids = request_json.get('rule_ids')
        if not isinstance(raw_rule_ids, list):
            return jsonify({'message': 'rule_ids must be a list of rule ids.'}), 417
        rule_ids = [_parse_rule_id(raw_rule_id) for raw_rule_id in raw_rule_ids]
        if None in rule_ids:
            return jsonify({'message': 'rule_ids must be a list of rule ids.'}), 417
        try:
            editor_id = _editor_id()
        except ValueError as error:
            return jsonify({'message': str(error)}), 401
        try:
            treesource.reorder_children(parent_id, rule_ids, last_modified_by=editor_id)
        except ValueError as error:
            return jsonify({'message': str(error)}), 422
        _emit_refresh_rules(rule_ids)
        return jsonify({'message': 'Rules reordered.'}), 200
    return _execute_rule_edit(reorder_rules_action)


@app.route('/delete_rule', methods=['POST'])
def delete_rule():
    def delete_rule_action():
        request_json = request.json
        if not isinstance(request_json, dict):
            return jsonify({'message': 'The request body must be a JSON object.'}), 417
        rule_id = _parse_rule_id(request_json.get('rule_id'))
        if rule_id is None:
            return jsonify({'message': 'A valid rule_id was not provided.'}), 417
        moderator_name = requestutils.extract_moderator_name()
        deleted_rules = treesource.delete_node(rule_id)
        if not deleted_rules:
            return jsonify({'message': f"No rule found for id {rule_id}."}), 404
        logssource.log_delete_rule(moderator_name, deleted_rules)
        deleted_rule_ids = [rule[NODE_FIELD_ID] for rule in deleted_rules]
        _emit_refresh_rules(deleted_rule_ids)
        print(f"Rule '{deleted_rules[0][NODE_FIELD_NAME]}' deleted by {moderator_name}, ids {deleted_rule_ids}")
        return jsonify({'deleted_rule_ids': deleted_rule_ids}), 200
    return _execute_rule_edit(delete_rule_action)
