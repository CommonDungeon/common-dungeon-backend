from request.flaskbase import app
from flask import jsonify


@app.route('/test_bot_communication')
def test_bot_communication():
    return jsonify({'message', 'Success'}), 200
