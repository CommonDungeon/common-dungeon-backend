from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from datetime import datetime
from model.abdatetime import AbDatetime


@app.route('convert_real_date_to_in_game_date', methods=['GET'])
def convert_real_date_to_in_game_date():
    def convert_real_date_to_in_game_date_action(token):
        request_args = request.args
        year = request_args.get('year', -1)
        month = request_args.get('month', -1)
        day = request_args.get('day', -1)
        hour = request_args.get('hour', -1)
        minute = request_args.get('minute', -1)
        second = request_args.get('second', -1)
        real_date = datetime(year=year, month=month, day=day, hour=hour, minute=minute, second=second) \
            if year > 0 and month > 0 and day > 0 and hour > 0 and minute > 0 and second > 0 \
            else datetime.now()
        ab_date = AbDatetime(real_date=real_date)
        return jsonify(
            {
                'year': ab_date.year,
                'month': ab_date.month,
                'day': ab_date.day,
                'hour': ab_date.hour,
                'minute': ab_date.minute,
                'second': ab_date.second
            }
        ), 200

    return requestutils.execute_regular_request(convert_real_date_to_in_game_date_action)
