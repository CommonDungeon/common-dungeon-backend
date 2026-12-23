import copy
import random
import unittest
from unittest.mock import patch

# First: importing a request module before flaskbase would be a circular import.
from request.flaskbase import app
from sqlalchemy import select

from controller import authorization, characters, magicshop
from db.database import session_scope
from db.tables import Item
from provider import charactersprovider, itemsprovider, magicshopprovider
from request import requestutils
from source import itemtablesource, magicshopsource, playerssource
from tests import catalog_item, fill_item_table
from tools.scratch import FakeRef

PLAYER = '100000000000000001'
OTHER_PLAYER = '100000000000000002'


def player_data(**fields) -> dict:
    return {
        'name': 'Tester',
        'player_role': 'Regular',
        'player_status': 'Active',
        'player_level': 3,
        'sessions_on_this_level': 0,
        'common_tokens': 20,
        'uncommon_tokens': 20,
        'rare_tokens': 20,
        'very_rare_tokens': 20,
        'legendary_tokens': 20,
        'last_played': 0,
        **fields,
    }


def whole_copy(name: str, **fields) -> dict:
    """An inventory entry in the old format."""
    return {**catalog_item(name), 'quantity': 1, 'index': 1, 'sellable': True, **fields}


def item_id(name: str) -> int:
    return itemtablesource.get_item_by_name(name)['id']


def item_row(name: str) -> Item:
    with session_scope() as session:
        return session.scalars(select(Item).where(Item.name == name)).one()


def item_count() -> int:
    return len(itemtablesource.get_items(in_catalog=None))


class ItemReferencesTest(unittest.TestCase):
    """The app's own code on a scratch item table, with Firebase in memory to read back what is stored."""

    def setUp(self):
        fill_item_table([
            catalog_item('Cloak', rarity='uncommon', rarity_level='minor', always_available=True),
            catalog_item('Hat', rarity='common', rarity_level='minor', always_available=True, variants=['Red', 'Blue']),
            catalog_item('Potion', rarity='common', rarity_level='minor', always_available=True, consumable=True),
            catalog_item('Potion Belt', rarity='uncommon', rarity_level='minor', always_available=True),
            catalog_item('Sword', description='Today it glows.'),
            catalog_item('Relic', rarity='artifact', rarity_level='', banned=True),
        ])
        self.players = FakeRef({PLAYER: player_data()})
        self.inventories = FakeRef({})
        self.shop = FakeRef()
        for source, name, reference in (
            (playerssource, 'players_ref', self.players),
            (playerssource, 'player_inventories_ref', self.inventories),
            (playerssource, 'player_characters_ref', FakeRef({})),
            (magicshopsource, 'shop_ref', self.shop),
            (magicshopsource, 'last_shop_date', FakeRef()),
        ):
            # create=True: the sources' references exist only once init_sources has run.
            patcher = patch.object(source, name, reference, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def store_inventory(self, *entries: dict):
        self.inventories.set({PLAYER: list(entries)})

    def stored_inventory(self) -> list[dict]:
        return (self.inventories.get() or {}).get(PLAYER, [])

    def forbid_matching_by_name(self):
        """Fails the test when an entry is stored without its item_id, which would then be looked up by name."""
        patcher = patch.object(itemtablesource, 'get_or_create_item_ids', side_effect=AssertionError)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tokens(self, rarity: str) -> int:
        return self.players.get()[PLAYER][f'{rarity}_tokens']


class ReadingTest(ItemReferencesTest):
    def test_a_reference_reads_like_a_whole_copy_plus_its_item_id(self):
        self.store_inventory({'item_id': item_id('Hat'), 'quantity': 2, 'index': 1, 'sellable': False, 'variant': 'Red',
                              'current_holder': 'Bob', 'rarity': 'common', 'rarity_level': 'minor'})
        self.assertEqual(playerssource.get_player(PLAYER)['inventory'], [whole_copy(
            'Hat', rarity='common', rarity_level='minor', always_available=True, variants=['Red', 'Blue'],
            quantity=2, sellable=False, variant='Red', current_holder='Bob', item_id=item_id('Hat'))])

    def test_the_rarity_a_copy_was_bought_at_wins_over_its_row(self):
        self.store_inventory(
            {'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'rarity': 'uncommon', 'rarity_level': 'minor'},
            # Its row has no price at all.
            {'item_id': item_id('Relic'), 'quantity': 1, 'index': 2, 'rarity': 'legendary', 'rarity_level': 'major'},
        )
        sword, relic = charactersprovider.get_player(PLAYER).inventory
        self.assertEqual((sword.rarity.rarity, sword.rarity.rarity_level), ('uncommon', 'minor'))
        self.assertEqual((relic.rarity.rarity, relic.rarity.rarity_level), ('legendary', 'major'))

    def test_an_item_that_left_the_catalog_still_reads(self):
        self.store_inventory({'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'rarity': 'rare',
                              'rarity_level': 'major'})
        itemtablesource.import_catalog([catalog_item('Cloak')], dry_run=False)
        self.assertEqual(playerssource.get_player(PLAYER)['inventory'][0]['description'], 'Today it glows.')

    def test_an_old_format_entry_passes_through_unchanged(self):
        entry = whole_copy('Sword', description='As it was when it was bought.')
        self.store_inventory(entry, {'item_id': item_id('Cloak'), 'quantity': 1, 'index': 2,
                                     'rarity': 'uncommon', 'rarity_level': 'minor'})
        self.players.set({PLAYER: player_data(reserved_items=[catalog_item('Cloak')])})
        self.shop.set([{**whole_copy('Sword'), 'sold': False}])
        player = playerssource.get_player(PLAYER)
        self.assertEqual(player['inventory'][0], entry)
        self.assertEqual(player['inventory'][1]['name'], 'Cloak')
        self.assertEqual(player['reserved_items'], [catalog_item('Cloak')])
        self.assertEqual(magicshopsource.get_magic_shop_items(), [{**whole_copy('Sword'), 'sold': False}])

    def test_an_id_that_does_not_exist_gives_a_placeholder(self):
        self.store_inventory({'item_id': 999999, 'quantity': 1, 'index': 1, 'rarity': 'rare', 'rarity_level': 'major'})
        self.players.set({PLAYER: player_data(reserved_items=[{'item_id': 999998}])})
        self.shop.set([{'item_id': 999999, 'index': 1, 'quantity': -1, 'sold': False, 'sellable': True}])
        with patch('builtins.print') as log:
            player = charactersprovider.get_player(PLAYER)
            sold_item_name = magicshop.sell_item(PLAYER, 1)
        self.assertEqual(player.inventory[0].name, 'Unknown item #999999')
        self.assertEqual(player.inventory[0].rarity.rarity, 'rare')
        self.assertEqual(player.reserved_items[0].name, 'Unknown item #999998')
        self.assertEqual(sold_item_name, '')
        self.assertIn('999998', ' '.join(str(call.args) for call in log.call_args_list))
        # Written back, it's still the same reference.
        charactersprovider.add_or_update_player(player)
        self.assertEqual(self.stored_inventory()[0]['item_id'], 999999)

    def test_reads_a_player_with_one_query_and_none_without_items(self):
        self.store_inventory(*({'item_id': item_id(name), 'quantity': 1, 'index': index, 'rarity': 'rare',
                                'rarity_level': 'major'} for index, name in enumerate(('Sword', 'Cloak', 'Hat'), 1)))
        self.players.set({PLAYER: player_data(reserved_items=[{'item_id': item_id('Sword')}]),
                          OTHER_PLAYER: player_data()})
        with patch.object(itemtablesource, 'get_items', wraps=itemtablesource.get_items) as get_items:
            playerssource.get_player(PLAYER)
            get_items.assert_called_once()
            playerssource.get_player(OTHER_PLAYER)
            get_items.assert_called_once()


class WritingTest(ItemReferencesTest):
    def test_an_old_format_entry_is_converted_when_its_player_is_written(self):
        self.store_inventory(
            whole_copy('SWORD', description='Yesterday it glowed.', rarity='uncommon', current_holder='Bob'),
            whole_copy('Homemade Ring', index=2, quantity=3, sellable=False, variant='Gold'),
        )
        self.players.set({PLAYER: player_data(reserved_items=[catalog_item('Cloak', rarity='uncommon')])})
        charactersprovider.add_or_update_player(charactersprovider.get_player(PLAYER))
        self.assertEqual(self.stored_inventory(), [
            {'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'sellable': True, 'current_holder': 'Bob',
             'rarity': 'uncommon', 'rarity_level': 'major'},
            {'item_id': item_id('Homemade Ring'), 'quantity': 3, 'index': 2, 'sellable': False, 'variant': 'Gold',
             'rarity': 'rare', 'rarity_level': 'major'},
        ])
        self.assertEqual(self.players.get()[PLAYER]['reserved_items'],
                         [{'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'major'}])
        ring = item_row('Homemade Ring')
        self.assertEqual((ring.in_catalog, ring.origin), (False, 'player_copy'))
        self.assertEqual(item_row('Sword').description, 'Today it glows.')

    def test_two_players_with_the_same_unknown_item_share_one_row(self):
        before = item_count()
        copies = {PLAYER: [whole_copy('Homemade Ring')], OTHER_PLAYER: [whole_copy('homemade ring')]}
        playerssource.update_in_player_inventories(copies)
        self.assertEqual(item_count(), before + 1)
        stored = self.inventories.get()
        self.assertEqual(stored[PLAYER][0]['item_id'], stored[OTHER_PLAYER][0]['item_id'])

    def test_a_new_row_keeps_the_table_checks(self):
        for name, fields, banned, always_available in (
            ('Common', {'rarity': 'Common', 'rarity_level': 'major'}, False, True),
            ('Banned common', {'rarity': 'common', 'banned': True}, True, False),
            ('Artifact', {'rarity': 'artifact'}, True, False),
            ('No level', {'rarity_level': ''}, True, False),
        ):
            with self.subTest(name):
                itemtablesource.get_or_create_item_ids([catalog_item(name, **fields)], 'player_copy')
                row = item_row(name)
                self.assertEqual((row.banned, row.always_available), (banned, always_available))
        self.assertNotIn('Common', [item['name'] for item in itemsprovider.get_static_shop_items()])

    def test_an_inventory_can_be_emptied(self):
        self.store_inventory(whole_copy('Sword'))
        playerssource.update_in_players({PLAYER: player_data(inventory=None, reserved_items=None)})
        self.assertEqual(self.stored_inventory(), [])
        self.assertNotIn('reserved_items', self.players.get()[PLAYER])


class PlayerActionsTest(ItemReferencesTest):
    def test_buying_stacks_only_what_was_paid_the_same(self):
        cloak = {'item_id': item_id('Cloak'), 'sellable': True, 'rarity': 'uncommon', 'rarity_level': 'major'}
        self.store_inventory({**cloak, 'quantity': 1, 'index': 1})
        self.shop.set([{'item_id': item_id('Cloak'), 'index': 1, 'quantity': 5, 'sold': False, 'sellable': True,
                        'rarity': 'uncommon', 'rarity_level': 'minor'}])
        self.forbid_matching_by_name()
        for _ in range(2):
            self.assertEqual(magicshop.sell_item(PLAYER, 1), 'Cloak')
        self.assertEqual(self.stored_inventory(), [
            {**cloak, 'quantity': 1, 'index': 1},
            {**cloak, 'quantity': 2, 'index': 2, 'rarity_level': 'minor'},
        ])
        self.assertEqual(self.tokens('uncommon'), 20 - 2 * 3)
        self.assertEqual(self.shop.get()[0]['quantity'], 3)

    def test_buying_stacks_with_an_old_format_entry(self):
        self.store_inventory(whole_copy('Sword'))
        self.shop.set([{'item_id': item_id('Sword'), 'index': 1, 'quantity': -1, 'sold': False, 'sellable': True}])
        magicshop.sell_item(PLAYER, 1)
        self.assertEqual([(entry['item_id'], entry['quantity']) for entry in self.stored_inventory()],
                         [(item_id('Sword'), 2)])

    def test_buying_adds_one_copy_when_two_entries_hold_the_same_item(self):
        self.store_inventory(whole_copy('Sword'), whole_copy('Sword', index=2))
        self.shop.set([{**whole_copy('Sword'), 'quantity': -1, 'sold': False}])
        magicshop.sell_item(PLAYER, 1)
        self.assertEqual([entry['quantity'] for entry in self.stored_inventory()], [2, 1])

    def test_selling_refunds_what_was_paid(self):
        # Its row costs 8 rare tokens. This copy was bought for 6 uncommon ones, so it refunds 4 of those.
        self.store_inventory({'item_id': item_id('Sword'), 'quantity': 2, 'index': 1, 'sellable': True,
                              'rarity': 'uncommon', 'rarity_level': 'major'})
        self.assertEqual(characters.refund_item_by_index(PLAYER, 1), 'Sword')
        self.assertEqual((self.tokens('uncommon'), self.tokens('rare')), (24, 20))
        self.assertEqual(self.stored_inventory()[0]['quantity'], 1)

    def test_an_entry_that_is_not_sellable_is_not_refunded(self):
        self.store_inventory({'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'sellable': False,
                              'rarity': 'rare', 'rarity_level': 'major'})
        self.assertEqual(characters.refund_item_by_index(PLAYER, 1), '')
        self.assertEqual(self.tokens('rare'), 20)

    def test_deleting_moves_the_later_entries_up(self):
        self.store_inventory(*({'item_id': item_id(name), 'quantity': 1, 'index': index, 'rarity': 'rare',
                                'rarity_level': 'major'} for index, name in enumerate(('Sword', 'Cloak'), 1)))
        self.assertTrue(characters.remove_item_by_index(PLAYER, 1))
        self.assertEqual([(entry['item_id'], entry['index']) for entry in self.stored_inventory()],
                         [(item_id('Cloak'), 1)])

    def test_setting_the_holder(self):
        entry = {'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'sellable': True, 'rarity': 'rare',
                 'rarity_level': 'major'}
        self.store_inventory(entry)
        characters.set_item_current_holder(PLAYER, 1, 'Bob')
        self.assertEqual(self.stored_inventory(), [{**entry, 'current_holder': 'Bob'}])

    def test_a_dummy_item_gets_its_own_row_once(self):
        for _ in range(2):
            characters.add_dummy_item_to_inventory(PLAYER, 'Homemade Ring', 'Rare', 'Minor', sellable=False)
        row = item_row('Homemade Ring')
        self.assertEqual((row.in_catalog, row.origin, row.banned), (False, 'dummy', True))
        self.assertEqual(self.stored_inventory(), [{'item_id': row.id, 'quantity': 2, 'index': 1, 'sellable': False,
                                                    'rarity': 'rare', 'rarity_level': 'minor'}])

    def test_a_dummy_item_with_the_name_of_an_item_refers_to_it(self):
        before = item_count()
        characters.add_dummy_item_to_inventory(PLAYER, 'sword', 'uncommon', 'minor', sellable=True)
        self.assertEqual(item_count(), before)
        item = charactersprovider.get_player(PLAYER).inventory[0]
        self.assertEqual((item.name, item.description, item.rarity.rarity), ('Sword', 'Today it glows.', 'uncommon'))

    def test_reserving_keeps_the_price_it_was_reserved_at(self):
        self.shop.set([{'item_id': item_id('Sword'), 'index': 1, 'quantity': -1, 'sold': False, 'sellable': True,
                        'rarity': 'rare', 'rarity_level': 'minor'}])
        characters.set_reserved_item(PLAYER, magicshop.get_shop_item(1))
        self.assertEqual(self.players.get()[PLAYER]['reserved_items'],
                         [{'item_id': item_id('Sword'), 'rarity': 'rare', 'rarity_level': 'minor'}])
        # The next catalog bans the item and drops its price: the player still loads.
        itemtablesource.import_catalog([catalog_item('Sword', rarity_level='', banned=True)], dry_run=False)
        item = characters.get_player_reserved_item(PLAYER)
        self.assertEqual((item.name, item.rarity.rarity_level, item.banned), ('Sword', 'minor', True))


class MagicShopTest(ItemReferencesTest):
    def test_a_generated_shop_holds_references(self):
        fill_item_table([catalog_item(f'{rarity} {number}', rarity=rarity)
                         for rarity in ('uncommon', 'rare') for number in range(15)])
        random.seed(9)
        self.forbid_matching_by_name()
        magicshop.generate_new_magic_shop('5,6')
        stored = self.shop.get()
        self.assertEqual(len(stored), magicshop.SHOP_MAX_NUMBER_OF_ITEMS)
        for index, entry in enumerate(stored, 1):
            self.assertEqual(set(entry),
                             {'item_id', 'index', 'quantity', 'sold', 'sellable', 'rarity', 'rarity_level'})
            self.assertEqual((entry['index'], entry['quantity'], entry['sold']), (index, -1, False))
        shop = magicshopprovider.get_magic_shop_items()
        self.assertEqual([item_id(item.name) for item in shop], [entry['item_id'] for entry in stored])

    def test_does_not_sell_an_item_banned_since_the_shop_was_generated(self):
        self.shop.set([{'item_id': item_id('Relic'), 'index': 1, 'quantity': -1, 'sold': False, 'sellable': True,
                        'rarity': 'rare', 'rarity_level': 'major'}])
        self.assertEqual(magicshop.sell_item(PLAYER, 1), '')
        self.assertEqual((self.stored_inventory(), self.tokens('rare')), ([], 20))

    def test_an_empty_shop_stays_none(self):
        self.assertIsNone(magicshopsource.get_magic_shop_items())


class RequestsTest(ItemReferencesTest):
    def setUp(self):
        super().setUp()
        for target, name, result in (
            (requestutils, 'check_token', True),
            (authorization, 'is_admin', True),
            (authorization, 'is_at_least_regular', True),
            (authorization, 'get_session', None),
        ):
            patcher = patch.object(target, name, return_value=result)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.test_client()
        self.headers = {'Authorization': 'Bearer token'}

    def post(self, url: str, body: dict):
        response = self.client.post(url, headers=self.headers, json=body)
        self.assertEqual(response.status_code, 200, response.json)

    def test_buying_from_the_static_shop(self):
        self.forbid_matching_by_name()
        for name, variant in (('Hat', 'Red'), ('Hat', 'Blue'), ('Hat', 'Red'), ('Potion', None), ('Potion Belt', None)):
            self.post('/buy_static_shop_item', {'player_id': PLAYER, 'item_name': name, 'variant': variant})
        hat = {'item_id': item_id('Hat'), 'sellable': True, 'rarity': 'common', 'rarity_level': 'minor'}
        self.assertEqual(self.stored_inventory(), [
            {**hat, 'quantity': 2, 'index': 1, 'variant': 'Red'},
            {**hat, 'quantity': 1, 'index': 2, 'variant': 'Blue'},
            # The potion is used up, so it isn't here. The belt isn't, whatever its name says.
            {'item_id': item_id('Potion Belt'), 'quantity': 1, 'index': 3, 'sellable': True, 'rarity': 'uncommon',
             'rarity_level': 'minor'},
        ])
        self.assertEqual((self.tokens('common'), self.tokens('uncommon')), (20 - 4, 20 - 3))

    def test_a_player_the_bot_sends_back_keeps_its_references(self):
        # The bot reads whole players, changes them and sends them back, without the fields it doesn't know.
        self.store_inventory({'item_id': item_id('Sword'), 'quantity': 1, 'index': 1, 'sellable': True,
                              'rarity': 'uncommon', 'rarity_level': 'minor'})
        self.players.set({PLAYER: player_data(
            reserved_items=[{'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'major'}])})
        before = (self.inventories.get(), self.players.get(), item_count())
        response = self.client.get(f'/get_player?player_id={PLAYER}&include_inventory=true', headers=self.headers)
        player = copy.deepcopy(response.json)
        for item in player['inventory'] + player['reserved_items']:
            del item['item_id']
        self.post('/update_in_players', {'players_data': {PLAYER: player}})
        self.assertEqual((self.inventories.get(), self.players.get(), item_count()), before)

    def test_set_in_magic_shop_takes_references_and_whole_items(self):
        own = {'quantity': -1, 'sold': False, 'sellable': True}
        self.post('/set_in_magic_shop', {'items': [
            {'item_id': item_id('Sword'), 'index': 1, **own},
            {**whole_copy('cloak', rarity='uncommon'), **own, 'index': 2},
        ]})
        self.assertEqual(self.shop.get(), [
            {'item_id': item_id('Sword'), 'index': 1, **own},
            {'item_id': item_id('Cloak'), 'index': 2, **own, 'rarity': 'uncommon', 'rarity_level': 'major'},
        ])
        items = self.client.get('/get_magic_shop_items', headers=self.headers).json
        self.assertEqual([(item['name'], item['rarity'], item['rarity_level']) for item in items],
                         [('Sword', 'rare', 'major'), ('Cloak', 'uncommon', 'major')])


if __name__ == '__main__':
    unittest.main()
