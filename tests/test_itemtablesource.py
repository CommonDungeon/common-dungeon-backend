import unittest

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from db.database import session_scope
from db.tables import Item
from source import itemtablesource
from tests import catalog_item, fill_item_table


def names(items: list[dict]) -> list[str]:
    return [item['name'] for item in items]


def item_row(**fields) -> Item:
    return Item(**{**catalog_item('Row'), 'in_catalog': True, 'origin': 'catalog', 'created_at': 1, 'updated_at': 1,
                   **fields})


def add_row(**fields):
    with session_scope() as session:
        session.add(item_row(**fields))


def read_row(name: str) -> Item:
    with session_scope() as session:
        return session.scalars(select(Item).where(Item.name == name)).one()


class ItemTableTest(unittest.TestCase):
    def setUp(self):
        fill_item_table([catalog_item('Sun Blade')])

    def assert_refused(self, constraint: str, **fields):
        with self.assertRaisesRegex(IntegrityError, constraint):
            add_row(**fields)

    def test_refuses_an_item_without_a_price_unless_it_is_banned(self):
        for fields in ({'rarity': 'varies'}, {'rarity': 'artifact'}, {'rarity_level': None}):
            with self.subTest(fields):
                self.assert_refused('ck_item_item_priced_unless_banned', **fields)
                add_row(name=f'Banned {fields}', banned=True, **fields)

    def test_refuses_a_common_that_is_not_always_available_unless_it_is_banned(self):
        for rarity_level in ('minor', 'major'):
            with self.subTest(rarity_level):
                common = {'rarity': 'common', 'rarity_level': rarity_level}
                self.assert_refused('ck_item_item_common_always_available_unless_banned', **common)
                add_row(name=f'Available {rarity_level}', always_available=True, **common)
                add_row(name=f'Banned {rarity_level}', banned=True, **common)

    def test_refuses_a_name_that_differs_only_in_capitalization(self):
        self.assert_refused('UNIQUE constraint failed: item.name', name='sun blade')

    def test_refuses_values_no_code_expects(self):
        self.assert_refused('item_name_not_blank', name='  ')
        self.assert_refused('item_rarity_lowercase', rarity='Rare')
        self.assert_refused('item_rarity_lowercase', rarity='', banned=True)
        self.assert_refused('item_rarity_level_minor_or_major', rarity_level='')
        self.assert_refused('item_variants_list', variants='Longsword')
        self.assert_refused('item_origin_known', origin='elsewhere')


class GetItemsTest(unittest.TestCase):
    def setUp(self):
        fill_item_table([
            catalog_item('banned relic', rarity='artifact', rarity_level='', banned=True),
            catalog_item('Cloak', rarity='uncommon', rarity_level='minor', always_available=True, attunement=True),
            catalog_item('Armor', rarity='very rare', variants=['Plate', 'Leather']),
            catalog_item('Potion', rarity='common', rarity_level='minor', always_available=True, consumable=True),
            catalog_item('Homebrew', rarity='legendary', official=False),
        ])
        add_row(name='Player copy', in_catalog=False, origin='player_copy')

    def test_without_filters_returns_the_catalog_sorted_by_name_ignoring_capitalization(self):
        self.assertEqual(names(itemtablesource.get_items()), ['Armor', 'banned relic', 'Cloak', 'Homebrew', 'Potion'])

    def test_each_filter(self):
        for filters, expected in (
            ({'banned': True}, ['banned relic']),
            ({'banned': False}, ['Armor', 'Cloak', 'Homebrew', 'Potion']),
            ({'always_available': True}, ['Cloak', 'Potion']),
            ({'always_available': False}, ['Armor', 'banned relic', 'Homebrew']),
            ({'attunement': True}, ['Cloak']),
            ({'consumable': True}, ['Potion']),
            ({'official': False}, ['Homebrew']),
            ({'rarity': 'Very Rare'}, ['Armor']),
            ({'rarity': ['common', 'LEGENDARY']}, ['Homebrew', 'Potion']),
            ({'rarity': []}, []),
            ({'rarity_level': 'Minor'}, ['Cloak', 'Potion']),
            ({'rarity_level': ('minor', 'major')}, ['Armor', 'Cloak', 'Homebrew', 'Potion']),
            ({'in_catalog': False}, ['Player copy']),
            ({'in_catalog': None}, ['Armor', 'banned relic', 'Cloak', 'Homebrew', 'Player copy', 'Potion']),
        ):
            with self.subTest(filters):
                self.assertEqual(names(itemtablesource.get_items(**filters)), expected)

    def test_filters_combine(self):
        self.assertEqual(names(itemtablesource.get_items(
            banned=False, always_available=True, rarity=['uncommon', 'rare'], rarity_level='minor', attunement=True
        )), ['Cloak'])
        self.assertEqual(itemtablesource.get_items(banned=True, always_available=True), [])

    def test_ids(self):
        ids = {item['name']: item['id'] for item in itemtablesource.get_items(in_catalog=None)}
        wanted = [ids['Potion'], ids['Player copy'], 999999]
        self.assertEqual(names(itemtablesource.get_items(ids=wanted)), ['Potion'])
        self.assertEqual(names(itemtablesource.get_items(ids=wanted, in_catalog=None)), ['Player copy', 'Potion'])
        self.assertEqual(itemtablesource.get_items(ids=[]), [])

    def test_an_item_has_the_shape_of_the_firebase_catalog_plus_its_id(self):
        armor, relic = itemtablesource.get_items()[:2]
        self.assertEqual(armor, {**catalog_item('Armor', rarity='very rare', variants=['Plate', 'Leather']),
                                 'id': armor['id']})
        self.assertEqual(relic['rarity_level'], '')
        self.assertNotIn('variants', relic)

    def test_get_item_by_name_ignores_capitalization_and_finds_items_outside_the_catalog(self):
        self.assertEqual(itemtablesource.get_item_by_name('PLAYER COPY')['name'], 'Player copy')
        self.assertIsNone(itemtablesource.get_item_by_name('Nothing'))


class ImportCatalogTest(unittest.TestCase):
    def setUp(self):
        fill_item_table([catalog_item('Kept'), catalog_item('Changed'), catalog_item('Dropped')])

    def test_creates_updates_and_retires(self):
        changed_id = read_row('Changed').id
        dropped_id = read_row('Dropped').id
        result = itemtablesource.import_catalog(
            [catalog_item('Kept'), catalog_item('CHANGED', rarity='Legendary'), catalog_item('New')], dry_run=False)
        self.assertEqual(result, {
            'created': ['New'],
            'updated': {'CHANGED': {'name': ('Changed', 'CHANGED'), 'rarity': ('rare', 'legendary')}},
            'retired': ['Dropped'],
            'refused': [],
        })
        self.assertEqual(names(itemtablesource.get_items()), ['CHANGED', 'Kept', 'New'])
        self.assertEqual(read_row('changed').id, changed_id)
        self.assertEqual(read_row('Dropped').id, dropped_id)
        self.assertFalse(read_row('Dropped').in_catalog)

    def test_touches_only_the_rows_that_change(self):
        with session_scope() as session:
            for row in session.scalars(select(Item)):
                row.created_at = row.updated_at = 1
        itemtablesource.import_catalog(
            [catalog_item('Kept'), catalog_item('Changed', price='5 gp'), catalog_item('Dropped')], dry_run=False)
        self.assertEqual(read_row('Kept').updated_at, 1)
        self.assertEqual(read_row('Changed').created_at, 1)
        self.assertGreater(read_row('Changed').updated_at, 1)

    def test_a_row_only_players_owned_joins_the_catalog(self):
        add_row(name='Homemade Ring', in_catalog=False, origin='player_copy')
        result = itemtablesource.import_catalog([catalog_item('Homemade Ring')], dry_run=False)
        self.assertEqual(result['updated'], {
            'Homemade Ring': {'in_catalog': (False, True), 'origin': ('player_copy', 'catalog')}})
        self.assertEqual(names(itemtablesource.get_items()), ['Homemade Ring'])

    def test_fills_in_what_the_json_may_leave_out(self):
        item = catalog_item('Sparse', rarity='VARIES', rarity_level='', banned=True, variants=[])
        for field in ('consumable', 'official', 'always_available'):
            del item[field]
        self.assertEqual(itemtablesource.import_catalog([item], dry_run=False)['refused'], [])
        row = read_row('Sparse')
        self.assertEqual((row.rarity, row.rarity_level, row.variants), ('varies', None, None))
        self.assertEqual((row.consumable, row.official, row.always_available), (False, False, False))

    def test_lists_every_refused_item_and_writes_nothing(self):
        before = itemtablesource.get_items()
        no_description = catalog_item('No description')
        del no_description['description']
        result = itemtablesource.import_catalog([
            catalog_item('New'),
            catalog_item('Changed', rarity='artifact'),
            catalog_item('Text', attunement='by a wizard'),
            no_description,
            catalog_item('Twice'),
            catalog_item('twice'),
            catalog_item(None),
        ], dry_run=False)
        self.assertEqual([name for name, _ in result['refused']],
                         ['Changed', 'Text', 'No description', 'twice', 'None'])
        self.assertEqual(itemtablesource.get_items(), before)

    def test_a_dry_run_reports_the_same_and_writes_nothing(self):
        before = itemtablesource.get_items()
        items = [catalog_item('Changed', banned=True), catalog_item('New')]
        dry_run_result = itemtablesource.import_catalog(items, dry_run=True)
        self.assertEqual(itemtablesource.get_items(), before)
        self.assertEqual(itemtablesource.import_catalog(items, dry_run=False), dry_run_result)

    def test_refuses_an_empty_catalog(self):
        with self.assertRaises(ValueError):
            itemtablesource.import_catalog([], dry_run=False)
