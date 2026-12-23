from source import itemtablesource
from model.rarity import rarity_strings_to_rarity
from source.sourcefields import *
from model.item import Item
from typing import Optional


# The two functions below are the shop rules: the static shop sells what is always
# available, the random magic shop draws from the rest, and banned items are in neither.
# rarity_level doesn't pick the shop, it only sets the token price. The item table makes
# sure that every item that isn't banned has a price, and that every common that isn't
# banned is always available.


def get_static_shop_items() -> list[dict]:
    return itemtablesource.get_items(banned=False, always_available=True)


def get_random_shop_pool(rarities) -> list[Item]:
    return map_item_data_to_item_list(
        itemtablesource.get_items(banned=False, always_available=False, rarity=rarities)
    )


def get_static_shop_item_by_name(item_name: str) -> Optional[Item]:
    for item in get_static_shop_items():
        if item[ITEM_FIELD_NAME] == item_name:
            return map_item_data_to_item(item)
    return None


def map_item_data_to_item_list(items_data: list) -> list[Item]:
    return list(map(lambda item: map_item_data_to_item(item), items_data))


def map_item_data_to_item(item) -> Item:
    return Item(
        name=item[ITEM_FIELD_NAME],
        description=item[ITEM_FIELD_DESCRIPTION],
        price=item[ITEM_FIELD_PRICE],
        rarity=rarity_strings_to_rarity(
            rarity=item[ITEM_FIELD_RARITY],
            rarity_level=item[ITEM_FIELD_RARITY_LEVEL]
        ),
        attunement=item[ITEM_FIELD_ATTUNEMENT],
        consumable=False if ITEM_FIELD_CONSUMABLE not in item else item[ITEM_FIELD_CONSUMABLE],
        official=False if ITEM_FIELD_OFFICIAL not in item else item[ITEM_FIELD_OFFICIAL],
        banned=False if ITEM_FIELD_BANNED not in item else item[ITEM_FIELD_BANNED],
        always_available=False if ITEM_FIELD_ALWAYS_AVAILABLE not in item else item[ITEM_FIELD_ALWAYS_AVAILABLE],
        variants=None if ITEM_FIELD_VARIANTS not in item else item[ITEM_FIELD_VARIANTS]
    )
