from request.flaskbase import app
from flask import request, jsonify
from model.tokenrarity import token_rarity_from_name, TokenRarity
from typing import Optional
from request import requestutils
from util import tokenutils
from controller import characters
from source import logssource


@app.route('/calculate_token_conversion', methods=['GET'])
def calculate_token_conversion():
    def calculate_token_conversion_action(token):
        request_args = request.args
        from_rarity: Optional[TokenRarity] = token_rarity_from_name(request_args.get('from_rarity'))
        to_rarity: Optional[TokenRarity] = token_rarity_from_name(request_args.get('to_rarity'))
        value: int = int(request_args.get('value'))
        if from_rarity and to_rarity and value:
            conversion_result = tokenutils.calculate_token_conversion(
                        value=value,
                        from_rarity=from_rarity,
                        to_rarity=to_rarity
                    )
            if conversion_result:
                return jsonify(
                    {
                        'subtracted': conversion_result.subtracted,
                        'added': conversion_result.added
                    }
                ), 200
            else:
                return jsonify({'message': 'Invalid arguments.'}), 417
        else:
            return jsonify({'message': 'Invalid arguments.'}), 417

    return requestutils.execute_regular_request(calculate_token_conversion_action)


@app.route('/do_token_conversion', methods=['POST'])
def do_token_conversion():
    def do_token_conversion_action(token):
        request_json = request.json
        player_id = requestutils.extract_player_id(token)
        from_rarity: Optional[TokenRarity] = token_rarity_from_name(request_json['from_rarity'])
        to_rarity: Optional[TokenRarity] = token_rarity_from_name(request_json['to_rarity'])
        value: int = request_json['value']
        if player_id and from_rarity and to_rarity and value:
            try:
                conversion_result = characters.do_token_conversion(
                    player_id=player_id,
                    value=value,
                    from_rarity=from_rarity,
                    to_rarity=to_rarity
                )
                if conversion_result:
                    logssource.log_token_conversion(player_id, conversion_result)
                    return jsonify({'message': 'Tokens converted successfully.'}), 200
                else:
                    return jsonify({'message': 'Not enough tokens to convert.'}), 417
            except ValueError:
                return jsonify({'message': f'Value Error. Invalid arguments. player_id={player_id}, '
                                           f'from_rarity={from_rarity}, '
                                           f'to_rarity{to_rarity}, value={value}'}), 417
        else:
            return jsonify({'message': f'Invalid arguments. player_id={player_id}, from_rarity={from_rarity}, '
                                       f'to_rarity{to_rarity}, value={value}'}), 417

    return requestutils.execute_regular_request(do_token_conversion_action)
