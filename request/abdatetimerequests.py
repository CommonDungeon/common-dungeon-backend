from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from datetime import datetime
from model.abdatetime import AbDatetime
from util.utils import in_range
from util.abdatetime import is_real_year_in_ab_range


@app.route('/convert_real_date_to_in_game_date', methods=['GET'])
def convert_real_date_to_in_game_date():
    def convert_real_date_to_in_game_date_action(token):
        request_args = request.args
        year = int(request_args.get('year', -1))
        month = int(request_args.get('month', -1))
        day = int(request_args.get('day', -1))
        hour = int(request_args.get('hour', -1))
        minute = int(request_args.get('minute', -1))
        second = int(request_args.get('second', -1))
        real_date = datetime(year=year, month=month, day=day, hour=hour, minute=minute, second=second) \
            if year > 0 and is_real_year_in_ab_range(year) and in_range(month, 1, 12) and in_range(day, 1, 31) and \
            in_range(hour, 0, 23) and in_range(minute, 0, 59) and in_range(second, 0, 59) \
            \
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
