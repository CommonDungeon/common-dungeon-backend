import random
import unittest
from unittest.mock import patch

from controller import magicshop
from provider import itemsprovider
from tests import catalog_item, fill_item_table
from tools.import_items import keep_legacy_shops
from util.utils import LEGENDARY, RARE, RARITIES, UNCOMMON, VERY_RARE


def shop_items() -> list[dict]:
    """10 items of each rarity for the random shop, and as many that are banned or always available."""
    items = [catalog_item(f'{rarity} {number}', rarity=rarity, rarity_level=('minor', 'major')[number % 2])
             for rarity in (UNCOMMON, RARE, VERY_RARE, LEGENDARY) for number in range(10)]
    for rarity in RARITIES:
        items.append(catalog_item(f'always available {rarity}', rarity=rarity, always_available=True))
        items.append(catalog_item(f'banned {rarity}', rarity=rarity, banned=True))
        items.append(catalog_item(f'banned always available {rarity}', rarity=rarity, banned=True,
                                  always_available=True))
    items.append(catalog_item('banned artifact', rarity='artifact', rarity_level='', banned=True))
    return items


class ShopRulesTest(unittest.TestCase):
    def setUp(self):
        fill_item_table(shop_items())
        random.seed(8)

    def test_the_static_shop_holds_exactly_what_is_always_available_and_not_banned(self):
        self.assertEqual({item['name'] for item in itemsprovider.get_static_shop_items()},
                         {f'always available {rarity}' for rarity in RARITIES})

    def test_the_random_shop_pool_holds_nothing_banned_or_always_available(self):
        with patch.object(itemsprovider, 'get_random_shop_pool', wraps=itemsprovider.get_random_shop_pool) as get_pool:
            magicshop.generate_random_shop_list('20')
        get_pool.assert_called_once_with([UNCOMMON, RARE, VERY_RARE, LEGENDARY])
        pool = itemsprovider.get_random_shop_pool(*get_pool.call_args.args)
        self.assertEqual({item.name for item in pool},
                         {f'{rarity} {number}' for rarity in (UNCOMMON, RARE, VERY_RARE, LEGENDARY)
                          for number in range(10)})

    def test_each_character_gets_an_item_of_their_tier_and_no_slot_holds_a_common(self):
        for levels, tiers, allowed in (
            ('2, 6, 11, 16', [LEGENDARY, VERY_RARE, RARE, UNCOMMON], {UNCOMMON, RARE, VERY_RARE, LEGENDARY}),
            ('9,1,5', [RARE, RARE, UNCOMMON], {UNCOMMON, RARE}),
            ('14', [VERY_RARE], {UNCOMMON, RARE, VERY_RARE}),
        ):
            for _ in range(20):
                shop = magicshop.generate_random_shop_list(levels)
                with self.subTest(levels):
                    self.assertEqual(len({item.name for item in shop}), magicshop.SHOP_MAX_NUMBER_OF_ITEMS)
                    self.assertEqual([item.rarity.rarity for item in shop[:len(tiers)]], tiers)
                    self.assertLessEqual({item.rarity.rarity for item in shop}, allowed)

    def test_legacy_shops_keep_what_the_old_rules_sold(self):
        # In the old catalog, minor or always_available meant the static shop, and nothing was banned.
        items = [
            catalog_item('Minor', rarity_level='minor'),
            catalog_item('Major'),
            catalog_item('Always', always_available=True),
            catalog_item('Major common', rarity='Common'),
            catalog_item('Longsword +4', rarity='Legendary'),
        ]
        keep_legacy_shops(items)
        fill_item_table(items)
        self.assertEqual([item['name'] for item in itemsprovider.get_static_shop_items()],
                         ['Always', 'Major common', 'Minor'])
        self.assertEqual([item.name for item in itemsprovider.get_random_shop_pool(RARITIES)], ['Major'])
