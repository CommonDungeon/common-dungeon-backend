from request.flaskbase import app
from request.flaskbase import socketio
from request import requestutils
from flask import jsonify


@app.route('/test_bot_communication')
def test_bot_communication():
    def test_bot_communication_action():
        return jsonify({'message': 'Success'}), 200

    return requestutils.execute_admin_request(test_bot_communication_action)


@app.route('/test_bot_update')
def test_bot_update():
    def test_bot_update_action():
        socketio.emit('test_update_event', {'test_message': 'some test message'})
        return {"status": "Update broadcasted to WebSocket clients"}, 200

    return requestutils.execute_admin_request(test_bot_update_action)
