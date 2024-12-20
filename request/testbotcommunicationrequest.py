from request.flaskbase import app
from request.flaskbase import socketio
from flask import jsonify


@app.route('/test_bot_communication')
def test_bot_communication():
    return jsonify({'message': 'Success'}), 200


@app.route('/test_bot_update')
def test_bot_update():
    socketio.emit('test_update_event', {'test_message': 'some test message'})
    return {"status": "Update broadcasted to WebSocket clients"}, 200
