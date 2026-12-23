from typing import Optional
from request.flaskbase import app
from flask import jsonify, request
from request import requestutils
from source import itemtablesource
from provider import itemsprovider
from util.utils import ARTIFACT, RARITIES, RARITY_LEVELS


def _parse_flag(raw_flag: Optional[str]) -> Optional[bool]:
    """A true or false query parameter, or None when it wasn't sent."""
    if raw_flag is None:
        return None
    if raw_flag.lower() not in ('true', 'false'):
        raise ValueError(f"'{raw_flag}' must be true or false.")
    return raw_flag.lower() == 'true'


def _parse_choices(raw_lists: list[str], choices) -> Optional[list[str]]:
    """The comma-separated values of a query parameter, or None when it wasn't sent."""
    if not raw_lists:
        return None
    values = [value.strip().lower() for raw_list in raw_lists for value in raw_list.split(',')]
    for value in values:
        if value not in choices:
            raise ValueError(f"'{value}' must be one of: {', '.join(choices)}.")
    return values


@app.route('/get_all_items', methods=['GET'])
def get_all_items():
    def get_all_items_action(token):
        try:
            filters = {
                'banned': _parse_flag(request.args.get('banned')),
                'always_available': _parse_flag(request.args.get('always_available')),
                'attunement': _parse_flag(request.args.get('attunement')),
                'consumable': _parse_flag(request.args.get('consumable')),
                'official': _parse_flag(request.args.get('official')),
                'rarity': _parse_choices(request.args.getlist('rarity'), (*RARITIES, ARTIFACT)),
                'rarity_level': _parse_choices(request.args.getlist('rarity_level'), RARITY_LEVELS),
            }
        except ValueError as error:
            return jsonify({'message': str(error)}), 400
        unknown_parameters = sorted(set(request.args) - set(filters))
        if unknown_parameters:
            return jsonify({'message': f"Unknown parameters: {', '.join(unknown_parameters)}."}), 400
        return jsonify(itemtablesource.get_items(**filters)), 200
    return requestutils.execute_regular_request(get_all_items_action)


@app.route('/get_all_static_shop_items', methods=['GET'])
def get_all_static_shop_items():
    def get_all_static_shop_items_action(token):
        items = itemsprovider.get_static_shop_items()
        return jsonify(items), 200
    return requestutils.execute_regular_request(get_all_static_shop_items_action)
