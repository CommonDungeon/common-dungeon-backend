from __future__ import print_function

import copy
from controller import characters
from provider import magicshopprovider, itemsprovider
from typing import Optional
from werkzeug.exceptions import Conflict
import random

from util import itemutils
from util.itemutils import *

# number restricted because of emoji limit
SHOP_MAX_NUMBER_OF_ITEMS = 20


def generate_new_magic_shop(character_levels_csv: str) -> str:
    magic_shop_list: list[Item] = generate_random_shop_list(character_levels_csv)
    shop_items: list[ShopItem] = list()
    magic_shop_string = ''
    counter = 1
    for magic_item in magic_shop_list:
        new_shop_item = ShopItem(
            name=magic_item.name,
            description=magic_item.description,
            price=magic_item.price,
            rarity=magic_item.rarity,
            attunement=magic_item.attunement,
            consumable=magic_item.consumable,
            official=magic_item.official,
            banned=magic_item.banned,
            always_available=magic_item.always_available,
            variants=magic_item.variants,
            quantity=infinite_quantity,
            index=counter,
            sold=False,
            sellable=True
        )
        shop_items.append(new_shop_item)
        magic_shop_string += get_unsold_item_row_string_emoji(new_shop_item)
        counter += 1
    magicshopprovider.set_in_magic_shop(shop_items)
    return magic_shop_string


def generate_random_shop_list(character_levels_csv: str) -> list[Item]:
    """One item of each character's tier, then uncommon items and up, to the highest tier, until the shop is full."""
    character_levels_list: list = split_strip(character_levels_csv, ',')
    if len(character_levels_list) >= SHOP_MAX_NUMBER_OF_ITEMS:
        raise Exception("Too many character levels. Can't generate that many items.")
    character_rarity_ordinal_list = list(map(lambda it: level_to_rarity_ordinal(int(it)), character_levels_list))
    character_rarity_ordinal_list.sort(reverse=True)
    max_rarity_ordinal = max(character_rarity_ordinal_list)
    pool: list[Item] = itemsprovider.get_random_shop_pool(
        [rarity for rarity in RARITIES if UNCOMMON_ORDINAL <= rarity_to_ordinal(rarity) <= max_rarity_ordinal]
    )
    magic_shop_list = list()
    for character_rarity_ordinal in character_rarity_ordinal_list:
        magic_item = random.choice(
            [item for item in pool if rarity_to_ordinal(item.rarity.rarity) == character_rarity_ordinal]
        )
        pool.remove(magic_item)
        magic_shop_list.append(magic_item)
    magic_shop_list.extend(random.sample(pool, SHOP_MAX_NUMBER_OF_ITEMS - len(magic_shop_list)))
    return magic_shop_list


def get_current_shop_string() -> str:
    items: list[ShopItem] = magicshopprovider.get_magic_shop_items()
    final_string = ''
    for item in items:
        if item.sold is False:
            final_string += get_unsold_item_row_string_emoji(item)
        else:
            final_string += get_sold_item_row_string(item)
    return final_string


def sell_item(player_id, item_index, item_name: str = None, variant: str = None) -> str:
    items: list[ShopItem] = magicshopprovider.get_magic_shop_items()
    if item_name is not None and any(item.index == item_index and item.name != item_name for item in items):
        raise Conflict(f'The magic shop has changed. {item_name} is no longer at index {item_index}.')
    sold_item_name = ''
    for item in items:
        if item.index == item_index and item.sold is False:
            if item.banned:
                return ''
            if item.quantity != infinite_quantity:
                item.quantity = item.quantity - 1
                quantity = item.quantity
                if quantity < 0:
                    raise Exception("Item already sold.")
                if quantity == 0:
                    item.sold = True
            # A copy, so that the variant isn't set on the shop's entry.
            inventory_item = copy.deepcopy(item)
            inventory_item.variant = variant
            if sell_item_general(player_id, inventory_item):
                sold_item_name = item.name
                # Writing the shop also updates its last date, from which the bot calculates when to post the next
                # shop, and it can undo a regeneration that happened during the sale.
                if item.quantity != infinite_quantity:
                    magicshopprovider.set_in_magic_shop(items)
    return sold_item_name


def sell_item_general(player_id, item: Item) -> bool:
    inventory_item = item
    if not isinstance(inventory_item, InventoryItem):
        inventory_item = InventoryItem(
            name=item.name,
            description=item.description,
            rarity=item.rarity,
            attunement=item.attunement,
            consumable=item.consumable,
            official=item.official,
            banned=item.banned,
            always_available=item.always_available,
            variants=item.variants,
            quantity=1,
            index=-1,  # Expected to be set by the item adding function
            price="no price set",
            sellable=True
        )
    if characters.subtract_player_tokens_for_rarity(player_id, item.rarity.rarity, item.rarity.rarity_level):
        item_name_lower = item.name.lower()
        is_probably_not_consumable = "potion" not in item_name_lower and "scroll" not in item_name_lower \
                                     and "ammunition" not in item_name_lower

        if not item.consumable and is_probably_not_consumable:
            characters.add_single_quantity_item_to_inventory(player_id, copy.deepcopy(inventory_item))
        return True
    return False


def get_item_name_by_index(index: int) -> str:
    items = magicshopprovider.get_magic_shop_items()
    for item in items:
        if item.index == index and not item.sold:
            return item.name


def get_shop_item_description(item_index) -> list:
    items = magicshopprovider.get_magic_shop_items()
    for item in items:
        if item.index == int(item_index):
            return itemutils.get_shop_item_description(item)
    return ["*couldn't find item description*"]


def get_shop_item(item_index) -> Optional[Item]:
    items = magicshopprovider.get_magic_shop_items()
    for item in items:
        if item.index == int(item_index):
            return item
    return None


def refund_item(player_id, item_rarity, item_rarity_level) -> bool:
    return characters.add_player_tokens_for_rarity(player_id, item_rarity, item_rarity_level)


def get_sold_item_string(player_id, item_name) -> str:
    return f'<@{player_id}> bought {item_name}.'


def get_failed_to_buy_item_string(player_id, item_name) -> str:
    return f'<@{player_id}> transaction for {item_name} failed.'


def get_refunded_item_string(player_id, item_name) -> str:
    return f'<@{player_id}> sold {item_name}.'
