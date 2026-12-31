import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from sqlalchemy import select

from config.environment import Environment, EnvironmentConfig
from controller.characters import DUMMY_ITEM_DESCRIPTION
from db.database import session_scope
from db.tables import Item
from source import itemtablesource
from tests import catalog_item, fill_item_table
from tools import migrate_items_to_sql
from tools.import_items import InputError
from tools.scratch import FakeRef

PLAYER = '100000000000000001'
OTHER_PLAYER = '100000000000000002'
INVENTORY = f'player_inventories/{PLAYER}'
OTHER_INVENTORY = f'player_inventories/{OTHER_PLAYER}'

MERGE_MAP = [
    {'from': 'Greatsword +1', 'to': '+1 Weapon', 'variant': '+1 Greatsword', 'note': ''},
    {'from': 'Sunblade', 'to': 'Sun Blade', 'variant': None},
    {'from': 'Homemade Ring', 'to': None, 'variant': None},
]


def whole_copy(name: str, index: int = 1, **fields) -> dict:
    return {**catalog_item(name), 'quantity': 1, 'index': index, 'sellable': True, **fields}


def dummy_copy(name: str, index: int = 1, **fields) -> dict:
    return whole_copy(name, index, description=DUMMY_ITEM_DESCRIPTION, banned=True, official=False, **fields)


def environment_data(*inventory: dict, **fields) -> dict:
    return {
        'players': {PLAYER: {'name': 'Tester'}, OTHER_PLAYER: {'name': 'Other tester'}},
        'player_inventories': {PLAYER: list(inventory)},
        **fields,
    }


def item_id(name: str) -> int:
    return itemtablesource.get_item_by_name(name)['id']


def rows_outside_catalog() -> dict:
    with session_scope() as session:
        return {row.name: (row.origin, row.description)
                for row in session.scalars(select(Item).where(Item.in_catalog.is_(False)))}


class MigrationTest(unittest.TestCase):
    def setUp(self):
        fill_item_table([
            catalog_item('Cloak', rarity='uncommon', rarity_level='minor', always_available=True),
            catalog_item('Sun Blade', description='Today it glows.'),
            catalog_item('+1 Weapon', variants=['+1 Greatsword', '+1 Maul']),
            catalog_item('Relic', rarity='artifact', rarity_level='', banned=True),
        ])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.update_file = os.path.join(directory.name, 'update.json')
        self.input_file = os.path.join(directory.name, 'input.json')
        self.dump_file = os.path.join(directory.name, 'dump.json')
        self.output = io.StringIO()

    def run_quietly(self, function, *args):
        with contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.output):
            return function(*args)

    def migrate(self, data: dict, merge_map: list = MERGE_MAP, apply: bool = False) -> int:
        """Runs the conversion on the test's own item table, so that its rows can be checked."""
        merge_map = {entry['from'].casefold(): entry for entry in merge_map}
        return self.run_quietly(migrate_items_to_sql.migrate, FakeRef(data), merge_map, self.update_file, apply)

    def update(self) -> dict:
        with open(self.update_file, encoding='utf-8') as file:
            return json.load(file)

    def write_input(self, data, path: str = None) -> str:
        path = path or self.input_file
        with open(path, 'w', encoding='utf-8') as file:
            json.dump(data, file)
        return path


class ConversionTest(MigrationTest):
    def test_every_kind_of_list_becomes_references_and_keeps_what_was_paid(self):
        data = environment_data(
            whole_copy('SUN blade', rarity='uncommon', rarity_level='minor', current_holder='Bob', sellable=False),
            whole_copy('Relic', 2, quantity=3, rarity='legendary'),
            magic_shop_items=[{**whole_copy('Cloak', rarity='uncommon'), 'quantity': -1, 'sold': False}],
        )
        data['players'][PLAYER]['reserved_items'] = [catalog_item('Cloak', rarity='uncommon')]
        self.assertEqual(self.migrate(data), 0)
        self.assertEqual(self.update(), {
            INVENTORY: [
                {'item_id': item_id('Sun Blade'), 'rarity': 'uncommon', 'rarity_level': 'minor', 'quantity': 1,
                 'index': 1, 'sellable': False, 'current_holder': 'Bob'},
                {'item_id': item_id('Relic'), 'rarity': 'legendary', 'rarity_level': 'major', 'quantity': 3,
                 'index': 2, 'sellable': True},
            ],
            f'players/{PLAYER}/reserved_items': [
                {'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'major'}],
            'magic_shop_items': [
                {'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'major', 'index': 1,
                 'quantity': -1, 'sellable': True, 'sold': False}],
        })
        self.assertEqual(rows_outside_catalog(), {})

    def test_the_merge_map_gives_the_item_and_its_variant(self):
        self.assertEqual(self.migrate(environment_data(whole_copy('greatsword +1'), whole_copy('Sunblade', 2))), 0)
        greatsword, sunblade = self.update()[INVENTORY]
        self.assertEqual((greatsword['item_id'], greatsword['variant']), (item_id('+1 Weapon'), '+1 Greatsword'))
        self.assertEqual(sunblade['item_id'], item_id('Sun Blade'))
        self.assertNotIn('variant', sunblade)

    def test_the_catalog_wins_over_the_merge_map_and_the_merge_map_over_other_rows(self):
        itemtablesource.get_or_create_item_ids([whole_copy('Sunblade')], 'player_copy')
        merge_map = [*MERGE_MAP, {'from': 'Cloak', 'to': 'Sun Blade'}]
        self.assertEqual(self.migrate(environment_data(whole_copy('Sunblade'), whole_copy('Cloak', 2)), merge_map), 0)
        self.assertEqual([entry['item_id'] for entry in self.update()[INVENTORY]],
                         [item_id('Sun Blade'), item_id('Cloak')])

    def test_what_the_catalog_lacks_gets_one_row_per_name_from_a_real_copy_if_there_is_one(self):
        data = environment_data(player_inventories={
            PLAYER: [dummy_copy('Homemade Ring'), dummy_copy('TestItem', 2)],
            OTHER_PLAYER: [whole_copy('homemade ring', description='Made at home.')],
        })
        self.assertEqual(self.migrate(data), 0)
        self.assertEqual(rows_outside_catalog(), {
            'homemade ring': ('player_copy', 'Made at home.'),
            'TestItem': ('dummy', DUMMY_ITEM_DESCRIPTION),
        })
        update = self.update()
        self.assertEqual(update[INVENTORY][0]['item_id'], update[OTHER_INVENTORY][0]['item_id'])

    def test_leaves_lists_of_references_alone(self):
        reference = {'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'minor', 'quantity': 1,
                     'index': 1, 'sellable': True}
        data = environment_data(player_inventories={
            PLAYER: [reference, whole_copy('Sun Blade', 2)],
            OTHER_PLAYER: [reference],
        })
        self.assertEqual(self.migrate(data), 0)
        update = self.update()
        self.assertEqual(list(update), [INVENTORY])
        self.assertEqual(update[INVENTORY][0], reference)
        self.assertEqual(update[INVENTORY][1]['item_id'], item_id('Sun Blade'))

    def test_stops_before_making_any_row_when_a_name_cannot_be_resolved(self):
        data = environment_data(whole_copy('Homemade Ring'))
        for merge in ({'from': 'Dagger', 'to': 'Knife'}, {'from': 'Dagger', 'to': '+1 Weapon', 'variant': '+1 Knife'}):
            with self.subTest(merge):
                self.assertEqual(self.migrate(data, [merge]), 1)
        self.assertEqual(rows_outside_catalog(), {})
        self.assertFalse(os.path.exists(self.update_file))

    def test_sends_nothing_when_an_entry_does_not_read_back_right(self):
        to_item_references = itemtablesource.to_item_references

        def without_holder(entries, own_fields):
            return to_item_references(entries, [field for field in own_fields if field != 'current_holder'])

        firebase = FakeRef(environment_data(whole_copy('Cloak', current_holder='Bob')))
        with patch.object(itemtablesource, 'to_item_references', without_holder), \
                patch.object(firebase, 'update') as send:
            self.assertEqual(self.run_quietly(migrate_items_to_sql.migrate, firebase, {}, self.update_file, True), 1)
        send.assert_not_called()
        self.assertIn('entry 1 (Cloak): current_holder is None', self.output.getvalue())

    def test_a_variant_that_a_reserved_item_cannot_store_is_reported(self):
        data = environment_data()
        data['players'][PLAYER]['reserved_items'] = [catalog_item('Greatsword +1')]
        self.assertEqual(self.migrate(data), 1)
        self.assertIn('variant is None', self.output.getvalue())


class CommandTest(MigrationTest):
    """main(), with the live Firebase replaced by one in memory."""

    def setUp(self):
        super().setUp()
        self.firebase = FakeRef(environment_data(whole_copy('Sunblade'), whole_copy('Homemade Ring', 2)))
        # Prod's data is at the root of Firebase, and its FakeRef keeps what is written to it.
        for patcher in (
            patch.object(EnvironmentConfig, 'CURRENT_ENV', Environment.PROD),
            patch.object(migrate_items_to_sql, 'live_firebase', lambda: contextlib.nullcontext(self.firebase)),
            patch.dict(os.environ, MAINTENANCE_MODE='1'),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def main(self, *args) -> int:
        return self.run_quietly(migrate_items_to_sql.main, [*args, '--update-file', self.update_file])

    def apply(self, env='prod') -> int:
        return self.main('--env', env, '--live', '--apply', '--merge-map', self.write_input({'entries': MERGE_MAP}))

    def restore(self, dump: dict, *args, env='prod') -> int:
        return self.main('--env', env, '--live', '--restore', self.write_input(dump, self.dump_file),
                         '--merge-map', self.write_input({'entries': MERGE_MAP}), *args)

    def migrated_dump(self, *inventory: dict, **fields) -> dict:
        """Fills Firebase with this data and migrates it. Returns the dump from before the migration."""
        self.firebase.set(environment_data(*inventory, **fields))
        dump = self.firebase.get()
        self.assertEqual(self.apply(), 0)
        self.output = io.StringIO()
        return dump

    def test_a_dry_run_writes_only_its_update_file(self):
        before = self.firebase.get()
        self.assertEqual(self.main('--env', 'prod', '--live'), 0)
        # Its rows are in the scratch copy, which starts with this database's items.
        self.assertEqual(rows_outside_catalog(), {})
        self.assertEqual(self.firebase.get(), before)
        self.assertEqual(len(self.update()[INVENTORY]), 2)

    def test_a_dry_run_for_another_environment_needs_a_catalog(self):
        dump = self.write_input({'test': environment_data(whole_copy('Hat')), **environment_data()})
        self.assertEqual(self.main('--env', 'test', '--dump', dump), 2)
        catalog_file = os.path.join(os.path.dirname(dump), 'catalog.json')
        with open(catalog_file, 'w', encoding='utf-8') as file:
            json.dump([catalog_item('Hat')], file)
        self.assertEqual(self.main('--env', 'test', '--dump', dump, '--catalog', catalog_file), 0)
        self.assertEqual(list(self.update()), [INVENTORY])

    def test_apply_sends_one_update_and_a_second_run_finds_nothing_to_do(self):
        with patch.object(self.firebase, 'update', wraps=self.firebase.update) as send:
            self.assertEqual(self.apply(), 0)
            send.assert_called_once_with(self.update())
            stored = self.firebase.get()['player_inventories'][PLAYER]
            self.assertEqual([entry['item_id'] for entry in stored], [item_id('Sun Blade'), item_id('Homemade Ring')])
            self.assertEqual(self.apply(), 0)
            send.assert_called_once()

    def test_a_run_after_a_failed_update_reuses_the_rows(self):
        with patch.object(self.firebase, 'update', side_effect=ConnectionError), self.assertRaises(ConnectionError):
            self.apply()
        ring = item_id('Homemade Ring')
        self.assertEqual(self.apply(), 0)
        self.assertEqual(self.firebase.get()['player_inventories'][PLAYER][1]['item_id'], ring)

    def test_apply_reports_live_data_that_does_not_read_back_right(self):
        with patch.object(self.firebase, 'update'):  # says it worked, and changes nothing
            self.assertEqual(self.apply(), 1)

    def test_apply_refuses_another_environment_and_an_app_that_is_running(self):
        with patch.object(self.firebase, 'update') as send:
            self.assertEqual(self.apply(env='test'), 2)
            with patch.dict(os.environ, MAINTENANCE_MODE=''):
                self.assertEqual(self.apply(), 2)
            for args in (('--dump', self.input_file), ('--live', '--catalog', self.input_file)):
                with self.subTest(args), self.assertRaises(SystemExit):
                    self.main('--env', 'prod', '--apply', *args)
        send.assert_not_called()

    def test_restore_gives_back_exactly_the_data_from_before_the_migration(self):
        dump = self.migrated_dump(
            players={
                PLAYER: {'name': 'Tester', 'rare_tokens': 3, 'reserved_items': [None, catalog_item('Cloak')]},
                OTHER_PLAYER: {'name': 'Other tester', 'rare_tokens': 1},
            },
            player_inventories={
                PLAYER: [whole_copy('SUN blade', current_holder='Bob'), whole_copy('greatsword +1', 2, quantity=2)],
                OTHER_PLAYER: [None, dummy_copy('Homemade Ring')],
            },
            player_characters={PLAYER: [{'character_name': 'Bob'}]},
            magic_shop_items=[{**whole_copy('Relic', rarity='legendary'), 'quantity': -1, 'sold': False}],
        )
        migrated = self.firebase.get()
        self.assertNotEqual(migrated, dump)
        self.assertEqual(self.restore(dump), 0)
        self.assertEqual(self.firebase.get(), migrated)  # a dry run
        with patch.object(self.firebase, 'update', wraps=self.firebase.update) as send:
            self.assertEqual(self.restore(dump, '--apply'), 0)
            send.assert_called_once_with(self.update())
            self.assertEqual(self.firebase.get(), dump)
            self.assertEqual(self.restore(dump, '--apply'), 0)
            send.assert_called_once()
        self.assertEqual(self.update(), {})
        # The other names and the format aren't changes that an admin has to correct.
        self.assertEqual(self.output.getvalue().count('Players whose items changed since the dump: 0'), 3)

    def test_restore_removes_the_lists_that_the_dump_does_not_have(self):
        dump = self.migrated_dump()
        cloak = {'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'minor'}
        in_inventory = {**cloak, 'quantity': 1, 'index': 1, 'sellable': True}
        self.firebase.update({
            'players/3': {'name': 'New player', 'rare_tokens': 2, 'reserved_items': [cloak]},
            'player_inventories/3': [in_inventory],
            INVENTORY: [in_inventory],
            f'players/{PLAYER}/reserved_items': [cloak],
            'magic_shop_items': [{**in_inventory, 'sold': False}],
        })
        self.assertEqual(self.restore(dump, '--apply'), 0)
        self.assertEqual(self.update(), dict.fromkeys((
            'player_inventories/3', INVENTORY, f'players/{PLAYER}/reserved_items', 'players/3/reserved_items',
            'magic_shop_items')))
        self.assertEqual(self.firebase.get(), {
            'players': {**dump['players'], '3': {'name': 'New player', 'rare_tokens': 2}}})

    def test_restore_does_not_bring_back_a_player_who_is_gone(self):
        dump = self.migrated_dump(
            players={PLAYER: {'name': 'Tester', 'reserved_items': [catalog_item('Cloak')]},
                     OTHER_PLAYER: {'name': 'Other tester'}},
            player_inventories={PLAYER: [whole_copy('Cloak')], OTHER_PLAYER: [whole_copy('Cloak')]},
        )
        for left_behind in (None, self.firebase.get()['player_inventories'][PLAYER]):
            with self.subTest(left_behind=left_behind):
                self.firebase.update({f'players/{PLAYER}': None, INVENTORY: left_behind})
                self.assertEqual(self.restore(dump, '--apply'), 0)
                self.assertEqual(self.firebase.get(), {
                    'players': {OTHER_PLAYER: {'name': 'Other tester'}},
                    'player_inventories': {OTHER_PLAYER: dump['player_inventories'][OTHER_PLAYER]},
                })
                self.assertIn(f'Tester ({PLAYER}): 1 inventory entries, 1 reserved items', self.output.getvalue())

    def test_restore_reports_the_changes_since_the_dump_and_leaves_the_tokens(self):
        dump = self.migrated_dump(
            whole_copy('Cloak'), whole_copy('Greatsword +1', 2, quantity=2), whole_copy('Relic', 3, sellable=False))
        cloak, greatsword, relic = self.firebase.get()['player_inventories'][PLAYER]
        self.firebase.update({
            f'players/{PLAYER}/rare_tokens': 7,
            f'players/{PLAYER}/reserved_items': [{key: cloak[key] for key in ('item_id', 'rarity', 'rarity_level')}],
            INVENTORY: [
                {**greatsword, 'quantity': 3, 'index': 1},
                {**relic, 'index': 2},
                {**cloak, 'item_id': item_id('Sun Blade'), 'index': 3},
                # The same item, bought at another rarity.
                {**cloak, 'rarity': 'uncommon', 'index': 4},
            ],
        })
        self.assertEqual(self.restore(dump, '--apply'), 0)
        output = self.output.getvalue()
        self.assertEqual(output.count('  - '), 5)
        self.assertIn(f"""Tester ({PLAYER}) (5)
  - disappears: Sun Blade (rare major), quantity 1
  - disappears: Cloak (uncommon major), quantity 1
  - comes back: Cloak (rare major), quantity 1
  - quantity 3 -> 2: Greatsword +1 (rare major)
  - reserved item disappears: Cloak (rare major), quantity 1
""", output)
        self.assertEqual(self.firebase.get(), {
            **dump, 'players': {**dump['players'], PLAYER: {'name': 'Tester', 'rare_tokens': 7}}})

    def test_restore_brings_back_a_list_that_became_empty(self):
        dump = self.migrated_dump(whole_copy('Cloak'))
        self.firebase.update({INVENTORY: None})  # the only inventory, so Firebase drops player_inventories too
        self.assertEqual(self.restore(dump, '--apply'), 0)
        self.assertEqual(self.firebase.get(), dump)
        self.assertIn('comes back: Cloak (rare major), quantity 1', self.output.getvalue())

    def test_restore_works_without_the_item_table(self):
        dump = self.migrated_dump(whole_copy('Cloak'))
        with patch.object(migrate_items_to_sql, 'check_item_table', side_effect=InputError('it has no item table')):
            self.assertEqual(self.restore(dump, '--apply'), 0)
        self.assertEqual(self.firebase.get(), dump)
        self.assertIn(f'disappears: item #{item_id("Cloak")} (rare major)', self.output.getvalue())

    def test_restore_compares_a_later_dump_in_a_dry_run(self):
        dump = self.migrated_dump(whole_copy('Cloak'))
        later_dump = self.write_input({'test': self.firebase.get()})
        self.assertEqual(self.main('--env', 'test', '--dump', later_dump,
                                   '--restore', self.write_input({'test': dump}, self.dump_file)), 0)
        self.assertEqual(self.update(), {INVENTORY: dump['player_inventories'][PLAYER]})

    def test_restore_refuses_a_dump_with_references_or_without_players(self):
        reference = {'item_id': item_id('Cloak'), 'rarity': 'uncommon', 'rarity_level': 'minor'}
        with patch.object(self.firebase, 'update') as send:
            for dump in (
                environment_data(whole_copy('Cloak'), {**reference, 'quantity': 1, 'index': 2}),
                environment_data(whole_copy('Cloak'), magic_shop_items=[{**reference, 'quantity': -1, 'index': 1}]),
                environment_data(players={PLAYER: {'name': 'Tester', 'reserved_items': [reference]}}),
                {'test': environment_data(whole_copy('Cloak'))},
            ):
                with self.subTest(dump):
                    self.output = io.StringIO()
                    self.assertEqual(self.restore(dump, '--apply'), 2)
                    self.assertIn('error: The dump to restore from', self.output.getvalue())
        send.assert_not_called()

    def test_restore_reports_live_data_that_does_not_read_back_right(self):
        dump = self.migrated_dump(whole_copy('Cloak'))
        with patch.object(self.firebase, 'update'):  # says it worked, and changes nothing
            self.assertEqual(self.restore(dump, '--apply'), 1)
        self.assertIn(f"read back right (1)\n  - {INVENTORY}\n", self.output.getvalue())

    def test_restore_with_apply_refuses_what_the_migration_refuses(self):
        dump = self.migrated_dump(whole_copy('Cloak'))
        with patch.object(self.firebase, 'update') as send:
            self.assertEqual(self.restore({'test': dump}, '--apply', env='test'), 2)
            with patch.dict(os.environ, MAINTENANCE_MODE=''):
                self.assertEqual(self.restore(dump, '--apply'), 2)
            for args in (('--dump', self.dump_file, '--apply'), ('--live', '--catalog', self.input_file)):
                with self.subTest(args), self.assertRaises(SystemExit):
                    self.main('--env', 'prod', '--restore', self.dump_file, *args)
        send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
