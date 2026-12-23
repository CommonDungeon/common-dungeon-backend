import unittest
from unittest.mock import patch

# First: importing a request module before flaskbase would be a circular import.
from request.flaskbase import app
from controller import authorization, staticshop
from request import requestutils
from source import itemtablesource
from tests import catalog_item, fill_item_table


class ItemRequestsTest(unittest.TestCase):
    def setUp(self):
        fill_item_table([
            catalog_item('Cloak', rarity='uncommon', rarity_level='minor', always_available=True),
            catalog_item('Potion', rarity='common', rarity_level='minor', always_available=True, consumable=True),
            catalog_item('Sword'),
            catalog_item('Wand', rarity='very rare', attunement=True),
            catalog_item('Relic', rarity='artifact', rarity_level='', banned=True, always_available=True),
        ])
        for target, name, result in (
            (requestutils, 'check_token', True),
            (authorization, 'is_at_least_regular', True),
            (authorization, 'get_session', None),
        ):
            patcher = patch.object(target, name, return_value=result)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.test_client()
        self.headers = {'Authorization': 'Bearer token'}

    def get(self, url: str):
        return self.client.get(url, headers=self.headers)

    def assert_names(self, url: str, expected: list[str]):
        response = self.get(url)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual([item['name'] for item in response.json], expected)

    def test_get_all_items_returns_every_catalog_item(self):
        self.assert_names('/get_all_items', ['Cloak', 'Potion', 'Relic', 'Sword', 'Wand'])
        self.assertEqual(self.get('/get_all_items').json, itemtablesource.get_items())

    def test_get_all_items_filters(self):
        for query, expected in (
            ('banned=true', ['Relic']),
            ('banned=False', ['Cloak', 'Potion', 'Sword', 'Wand']),
            ('always_available=true', ['Cloak', 'Potion', 'Relic']),
            ('attunement=true', ['Wand']),
            ('consumable=true', ['Potion']),
            ('official=false', []),
            ('rarity=artifact', ['Relic']),
            ('rarity_level=minor', ['Cloak', 'Potion']),
            ('banned=false&rarity=rare,very rare', ['Sword', 'Wand']),
            ('rarity=Rare,%20Very%20Rare', ['Sword', 'Wand']),
            ('rarity=rare&rarity=common', ['Potion', 'Sword']),
        ):
            with self.subTest(query):
                self.assert_names(f'/get_all_items?{query}', expected)

    def test_get_all_items_refuses_unknown_parameters_and_values(self):
        for query, mentioned in (
            ('colour=red', 'colour'),
            ('in_catalog=false', 'in_catalog'),
            ('banned=yes', 'yes'),
            ('banned=', "''"),
            ('rarity=rare,mythic', 'mythic'),
            ('rarity=', "''"),
            ('rarity_level=medium', 'medium'),
        ):
            with self.subTest(query):
                response = self.get(f'/get_all_items?{query}')
                self.assertEqual(response.status_code, 400)
                self.assertIn(mentioned, response.json['message'])

    def test_both_static_shop_lists_leave_out_banned_items(self):
        self.assert_names('/get_all_static_shop_items', ['Cloak', 'Potion'])
        self.assert_names('/static_shop_items', ['Cloak', 'Potion'])
        self.assertEqual([item['price_in_tokens'] for item in self.get('/static_shop_items').json], [3, 1])

    def test_the_minor_and_major_lists_are_gone(self):
        for url in ('/get_all_minor_items', '/get_all_major_items'):
            self.assertEqual(self.get(url).status_code, 404)

    def test_buy_static_shop_item(self):
        with patch.object(staticshop, 'sell_item', return_value=True) as sell_item:
            response = self.client.post('/buy_static_shop_item', headers=self.headers,
                                        json={'player_id': '7', 'item_name': 'Cloak', 'variant': 'Red'})
        self.assertEqual(response.status_code, 200)
        sell_item.assert_called_once()
        player_id, item = sell_item.call_args.args
        self.assertEqual((player_id, item.name, item.variant), ('7', 'Cloak', 'Red'))

    def test_buying_what_the_static_shop_does_not_sell_is_a_404(self):
        with patch.object(staticshop, 'sell_item') as sell_item:
            for name in ('Sword', 'Relic', 'Nothing'):
                with self.subTest(name):
                    response = self.client.post('/buy_static_shop_item', headers=self.headers,
                                                json={'player_id': '7', 'item_name': name})
                    self.assertEqual(response.status_code, 404)
                    self.assertIn(name, response.json['message'])
        sell_item.assert_not_called()
