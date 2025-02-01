from flask import jsonify
from request import requestutils
from source import logssource
from request.flaskbase import app


@app.route('/get_all_session_logs')
def get_all_session_logs():
    def get_all_session_logs_action(token):
        return jsonify(logssource.get_all_session_logs()), 200

    return requestutils.execute_regular_request(get_all_session_logs_action)
