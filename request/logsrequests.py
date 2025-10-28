from flask import jsonify, request
from request import requestutils
from source import logssource
from request.flaskbase import app
from datetime import datetime


@app.route('/get_all_session_logs')
def get_all_session_logs():
    def get_all_session_logs_action(token):
        return jsonify(logssource.get_all_session_logs()), 200

    return requestutils.execute_regular_request(get_all_session_logs_action)


@app.route('/get_session_logs_range', methods=['GET'])
def get_session_logs_range():
    def get_session_logs_range_action(token):
        start_timestamp = request.args.get('start')
        end_timestamp = request.args.get('end')

        if not start_timestamp or not end_timestamp:
            return jsonify({'message': 'Both start and end timestamps are required.'}), 417

        try:
            start = int(start_timestamp)
            end = int(end_timestamp)
        except ValueError:
            return jsonify({'message': 'Timestamps must be valid integers.'}), 400

        # Validate that timestamps can be converted to actual datetime objects
        try:
            datetime.fromtimestamp(start)
            datetime.fromtimestamp(end)
        except (ValueError, OSError, OverflowError) as e:
            return jsonify({'message': f'Invalid timestamp values: {str(e)}'}), 400

        if start > end:
            return jsonify({'message': 'Start timestamp must be less than or equal to end timestamp.'}), 400

        logs = logssource.get_session_logs_range(start, end)
        return jsonify(logs), 200

    return requestutils.execute_regular_request(get_session_logs_range_action)
