from firebase_admin import db
from source.sourcefields import *
import json
import copy
import re

global items_ref
global items_ref_2


def init_items_source(is_test: bool):
    prefix = "/test" if is_test else ""
    global items_ref_2
    items_ref_2 = db.reference(f"all_items2")


def get_all_items() -> list:
    return list(items_ref_2.get().values())


def get_all_minor_items():
    return sorted(
        items_ref_2.order_by_child(ITEM_FIELD_RARITY_LEVEL).equal_to("minor").get().values(),
        key=lambda value: value[ITEM_FIELD_NAME]
    )


def get_all_static_shop_items():
    static_shop_items = get_all_minor_items()
    for item in items_ref_2.order_by_child(ITEM_FIELD_ALWAYS_AVAILABLE).equal_to(True).get().values():
        static_shop_items.append(item)
    return sorted(
        static_shop_items,
        key=lambda value: value[ITEM_FIELD_NAME]
    )


def get_all_major_items():
    return sorted(
        items_ref_2.order_by_child(ITEM_FIELD_RARITY_LEVEL).equal_to("major").get().values(),
        key=lambda value: value[ITEM_FIELD_NAME]
    )


def add_item(
        name: str,
        description: str,
        price: str,
        rarity: str,
        rarity_level: str,
        attunement: bool,
        consumable: bool,
        official: bool,
        banned: bool,
        always_available: bool,
        variants: list[str] = None
):
    item = create_item(
        name=name,
        description=description,
        price=price,
        rarity=rarity,
        rarity_level=rarity_level,
        attunement=attunement,
        consumable=consumable,
        official=official,
        banned=banned,
        always_available=always_available,
        variants=variants
    )
    items_ref_2.child(name).set(item)


def add_fields_to_items(fields: dict, item_names: list[str] = None):
    """
    Adds fields with assigned values to items in all_items2 without reinitializing.
    If item_names is provided, only those items are updated. Otherwise, all items are updated.
    Usage:
        add_fields_to_items({"new_field": "default_value"})
        add_fields_to_items({"new_field": "default_value"}, ["Bag of Holding", "Cloak of Protection"])
    """
    all_items = items_ref_2.get()
    if not all_items:
        return
    updates = {}
    if item_names:
        target_keys = [key for key in all_items if any(name in key for name in item_names)]
    else:
        target_keys = list(all_items.keys())
    for item_key in target_keys:
        for field, value in fields.items():
            updates[f"{item_key}/{field}"] = value
    if updates:
        items_ref_2.update(updates)


# All of bellow's script is used to initialize the items in the database.
def mix_all_items_and_all_items_2():
    items: list = items_ref.get()
    items2: list = list(items_ref_2.get().values())
    new_list: list = copy.deepcopy(items2)
    for item in items:
        rarity_level = item[field_rarity_level]
        if rarity_level == 'MINOR':
            item[field_rarity_level] = init_TYPE_MINOR
        elif rarity_level == 'MAJOR':
            item[field_rarity_level] = init_TYPE_MAJOR
        has_match = False
        for item2 in items2:
            name1 = item[field_name]
            name2 = item2[field_name]
            if name1 == name2 or name1 in name2 or name2 in name1 or name1[:7] in name2 or name2[:7] in name1:
                has_match = True
        if not has_match and item[field_name] not in excluded_item_names:
            item['consumable'] = item[field_name] in consumable_items
            new_list.append(item)
    
    # Also filter out excluded items from the final list
    new_list = [item for item in new_list if item[field_name] not in excluded_item_names]
    
    items_ref_2.set({item['name']: item for item in new_list})


def init_in_firebase():
    new_items = list()
    with open('items_update.json', 'r', encoding='utf-8') as items:
        items_json = json.load(items)
        items_list = items_json['item']
        grouped_items_list = items_json['itemGroup']
    for item in items_list:
        append_new_item(new_items, item)
    for item in grouped_items_list:
        if field_items in item and len(item[field_items]) > 0 and field_entries in item:
            for specific_name in item[field_items]:
                fixed_name = specific_name.split("|")[0]
                item_copy = copy.deepcopy(item)
                item_copy[field_name] = fixed_name
                append_new_item(new_items, item_copy)
    for item in manually_inserted_items():
        new_items.append(item)
    items_ref_2.set({item['name']: item for item in new_items})


def extract_to_json():
    data = {
        "items": []
    }
    with open('items_update.json', 'r', encoding='utf-8') as items:
        items_json = json.load(items)
        items_list = items_json['item']
        grouped_items_list = items_json['itemGroup']
        for item in items_list:
            if field_source in item and item[field_source] in permitted_sources:
                data["items"].append(item)
        for item in grouped_items_list:
            if field_source in item and item[field_source] in permitted_sources:
                data["items"].append(item)
    with open('filtered_items.json', 'w', encoding='utf-8') as items_file_write:
        json.dump(data, items_file_write, indent=4)


def append_new_item(new_items: list, item):
    if field_name in item and len(item[field_name]) > 0 and item[field_name] not in prohibited_items_by_name and \
            field_source in item and item[field_source] in permitted_sources and field_rarity in item and item[
            field_rarity] in permitted_rarities:

        if field_entries in item and isinstance(item[field_entries], list) and len(item[field_entries]) > 0 and \
                isinstance(item[field_entries][0], str) and '#itemEntry' in item[field_entries][0]:
            return

        translation_table = str.maketrans('', '', '$#[]/.')
        translated_item_name = item['name'].translate(translation_table)
        new_items.append({
            "name": translated_item_name,
            "attunement": True if field_req_attune in item and ((isinstance(item[field_req_attune], bool) and item[
                field_req_attune]) or (isinstance(item[field_req_attune], str) and len(item[field_req_attune]) > 0))
            else False,
            "banned": translated_item_name in banned_items,
            "official": True,
            "price": "undetermined",
            "rarity": item[field_rarity],
            field_rarity_level: extract_rarity_level(item, translated_item_name),
            "description": description_from_entries(item[field_entries]) if field_entries in item
            else "*missing description*",
            "consumable": translated_item_name in consumable_items,
            "always_available": is_always_available(translated_item_name)
        })


def extract_rarity_level(item, translated_item_name) -> str:
    return init_TYPE_MINOR if should_be_minor(translated_item_name) else item[field_tier] \
        if field_tier in item and item[field_tier] in permitted_rarity_levels else init_TYPE_MAJOR


def should_be_minor(item_name) -> bool:
    return any(partial_name in item_name for partial_name in partial_names_of_items_to_be_made_minor)


def is_always_available(item_name) -> bool:
    return any(partial_name in item_name for partial_name in always_available_partial_item_names)


def description_from_entries(entries: list[str, dict]) -> str:
    final_string = ''
    for entry in entries:
        if isinstance(entry, str):
            final_string += f'{entry}\n'
        elif isinstance(entry, dict):
            if field_type in entry and entry[field_type] == 'entries' and field_entries in entry:
                final_string += f'**{entry[field_name]}**\n{description_from_entries(entry[field_entries])}\n'
            elif field_type in entry and entry[field_type] == 'list':
                for description_entry in entry[field_items]:
                    description_value = description_entry
                    if isinstance(description_value, dict) and field_type in description_value and description_value[
                            field_type] == 'item' and field_name in description_value and field_entries in\
                            description_value:
                        description_value = f'**{description_value[field_name]}.** ' \
                                            f'{description_from_entries(description_value[field_entries])}'
                    final_string += f'- {description_value}\n'
            elif field_type in entry and entry[field_type] == 'table':
                col_labels: list[str] = entry['colLabels']
                number_of_cols = len(col_labels)
                rows: list[list[str]] = entry['rows']
                for row in rows:
                    for i in range(0, number_of_cols):
                        label = col_labels[i]
                        value = row[i]
                        if isinstance(value, dict) and 'roll' in value and 'exact' in value['roll']:
                            value = value['roll']['exact']
                        final_string += f'**{label}:** {value}\n'
                    final_string += '\n'
    return replace_text(final_string)


def replace_text(input_string):
    return re.sub(r'{@\w+ ([^|}]*)[^}]*}', r'\1', input_string)


field_name = 'name'
field_source = 'source'
field_req_attune = 'reqAttune'
field_rarity = 'rarity'
field_tier = 'tier'
field_entries = 'entries'
field_type = 'type'
field_items = 'items'
field_rarity_level = "rarity_level"

permitted_sources = ['PHB', 'DMG', 'MM', 'VGM', 'XGE', 'MTF', 'TCE', 'FTD', 'MPMM', 'BGG', 'BMT',
                     'ERLW', 'MOT', 'SCC', 'AAG', 'SatO',
                     'HotDQ', 'PotA', 'OotA', 'SKT', 'TftYP', 'ToA', 'WDH', 'WDMM',
                     'GoS', 'BGDiA', 'IDRotF', 'CM', 'WBtW', 'DSotDQ', 'PaBTSO']

prohibited_items_by_name = [
    'Horned Ring', 'Korolnor Scepter', 'Mind Crystal (Subtle)'
]

partial_names_of_items_to_be_made_minor = [
    'Devastation Orb of', 'Mind Crystal', "Orc Stone"
]

banned_items = [
    'Deck of Wonder'
]

always_available_partial_item_names = [
    "Rod of the Pact Keeper",
    "Rhythm-Maker's Drum",
    "Moon Sickle",
    "Dragonhide Belt",
    "Bloodwell Vial",
    "Arcane Grimoire",
    "Amulet of the Devout",
    "All-Purpose Tool"
]

consumable_items = [
    "Ammunition (+1) (Per)",
    "Ammunition (+2) (Per)",
    "Ammunition (+3) (Per)",
    "Arrow of Slaying",
    "Walloping Ammunition",

    "Bag of Beans",
    "Bead of Force",
    "Bead of Nourishment",
    "Bead of Refreshment",
    "Chime of Opening",
    "Devastation Orb of Air",
    "Devastation Orb of Earth",
    "Devastation Orb of Fire",
    "Devastation Orb of Water",
    "Dust of Disappearance",
    "Dust of Dryness",
    "Dust of Sneezing and Choking",
    "Elemental Gem, Blue Sapphire",
    "Elemental Gem, Emerald",
    "Elemental Gem, Red Corundum",
    "Elemental Gem, Yellow Diamond",
    "Elixir of Health",
    "Keoghtom's Ointment",
    "Mind Crystal (Careful)",
    "Mind Crystal (Distant)",
    "Mind Crystal (Empowered)",
    "Mind Crystal (Extended)",
    "Mind Crystal (Heightened)",
    "Mind Crystal (Quickened)",
    "Mystery Key",
    "Necklace of Fireballs",
    "Nolzur's Marvelous Pigments",
    "Oil of Etherealness",
    "Oil of Sharpness",
    "Oil of Slipperiness",
    "Orc Stone"
    "Perfume of Bewitching",
    "Philter of Love",
    "Pixie Dust"
    "Pot of Awakening",

    "Potion of Animal Friendship",
    "Potion of Clairvoyance",
    "Potion of Climbing",
    "Potion of Cloud Giant Strength",
    "Potion of Diminution",
    "Potion of Fire Breath",
    "Potion of Fire Giant Strength",
    "Potion of Flying",
    "Potion of Frost Giant Strength",
    "Potion of Gaseous Form",
    "Potion of Greater Healing",
    "Potion of Growth",
    "Potion of Healing",
    "Potion of Heroism",
    "Potion of Hill Giant Strength",
    "Potion of Invisibility",
    "Potion of Invulnerability",
    "Potion of Longevity",
    "Potion of Mind Reading",
    "Potion of Poison",
    "Potion of Speed",
    "Potion of Stone Giant Strength",
    "Potion of Storm Giant Strength",
    "Potion of Superior Healing",
    "Potion of Supreme Healing",
    "Potion of Vitality",
    "Potion of Water Breathing",

    "Robe of Useful Items",
    "Scroll of Protection from Aberrations",
    "Scroll of Protection from Beasts",
    "Scroll of Protection from Celestials",
    "Scroll of Protection from Elementals",
    "Scroll of Protection from Fey",
    "Scroll of Protection from Fiends",
    "Scroll of Protection from Plants",
    "Scroll of Protection from Undead",
    "Sovereign Glue",

    "Spell Scroll (Cantrip)",
    "Spell Scroll (1st Level)",
    "Spell Scroll (2nd Level)",
    "Spell Scroll (3rd Level)",
    "Spell Scroll (4th Level)",
    "Spell Scroll (5th Level)",
    "Spell Scroll (6th Level)",
    "Spell Scroll (7th Level)",
    "Spell Scroll (8th Level)",
    "Spell Scroll (9th Level)",

    "Spellwrought Tattoo (1st Level)",
    "Spellwrought Tattoo (2nd Level)",
    "Spellwrought Tattoo (3rd Level)",
    "Spellwrought Tattoo (4th Level)",
    "Spellwrought Tattoo (5th Level)",
    "Spellwrought Tattoo (Cantrip)",

    "Universal Solvent",

    "Tome of Clear Thought",
    "Tome of Leadership and Influence",
    "Tome of Understanding",
    "Manual of Bodily Health",
    "Manual of Gainful Exercise",
    "Manual of Quickness of Action"
]

init_COMMON = "common"
init_UNCOMMON = "uncommon"
init_RARE = "rare"
init_VERY_RARE = "very rare"
init_LEGENDARY = "legendary"
init_TYPE_MINOR = "minor"
init_TYPE_MAJOR = "major"

permitted_rarities = [init_COMMON, init_UNCOMMON, init_RARE, init_VERY_RARE, init_LEGENDARY]
permitted_rarity_levels = [init_TYPE_MINOR, init_TYPE_MAJOR]


excluded_item_names = [
    # ===== BASIC +X WEAPONS =====
    # Simple numerical bonuses without unique properties
    
    # Melee Weapons
    "Battleaxe +1", "Battleaxe +2", "Battleaxe +3",
    "Club +1", "Club +2", "Club +3", 
    "Dart +1", "Dart +2", "Dart +3",
    "Flail +1", "Flail +2", "Flail +3",
    "Glaive +1", "Glaive +2", "Glaive +3",
    "Greatclub +1", "Greatclub +2", "Greatclub +3",
    "Greatsword +1", "Greatsword +2", "Greatsword +3",
    "Halberd +1", "Halberd +2", "Halberd +3",
    "Handaxe +1", "Handaxe +2", "Handaxe +3",
    "Lance +1", "Lance +2", "Lance +3",
    "Longsword +1", "Longsword +2", "Longsword +3",
    "Mace +1", "Mace +2", "Mace +3",
    "Maul +1", "Maul +2", "Maul +3",
    "Morningstar +1", "Morningstar +2", "Morningstar +3",
    "Pike +1", "Pike +2", "Pike +3",
    "Quarterstaff +1", "Quarterstaff +2", "Quarterstaff +3",
    "Rapier +1", "Rapier +2", "Rapier +3",
    "Shortsword +1", "Shortsword +2", "Shortsword +3",
    "Sickle +1", "Sickle +2", "Sickle +3",
    "Spear +1", "Spear +2", "Spear +3",
    "Warhammer +1", "Warhammer +2", "Warhammer +3",
    "Dagger +1", "Dagger +2", "Dagger +3",
    "Greataxe +1", "Greataxe +2", "Greataxe +3",
    "Javelin +1", "Javelin +2", "Javelin +3",
    "Light Hammer +1", "Light Hammer +2", "Light Hammer +3",
    "Scimitar +1", "Scimitar +2", "Scimitar +3",
    "Trident +1", "Trident +2", "Trident +3",
    "War Pick +1", "War Pick +2", "War Pick +3",
    "Whip +1", "Whip +2", "Whip +3",

    # Ranged Weapons
    "Blowgun +1", "Blowgun +2", "Blowgun +3",
    "Crossbow, hand +1", "Crossbow, hand +2", "Crossbow, hand +3",
    "Crossbow, heavy +1", "Crossbow, heavy +2", "Crossbow, heavy +3",
    "Crossbow, light +1", "Crossbow, light +2", "Crossbow, light +3",
    "Shortbow +1", "Shortbow +2", "Shortbow +3",
    "Longbow +1", "Longbow +2", "Longbow +3",
    "Sling +1", "Sling +2", "Sling +3",

    # ===== BASIC +X ARMOR =====
    # Simple AC bonuses without unique properties
    "Breastplate Armor +1", "Breastplate Armor +2", "Breastplate Armor +3",
    "Chain Mail Armor +1", "Chain Mail Armor +2", "Chain Mail Armor +3",
    "Chain Shirt Armor +1", "Chain Shirt Armor +2", "Chain Shirt Armor +3",
    "Half Plate Armor +1", "Half Plate Armor +2", "Half Plate Armor +3",
    "Hide Armor +1", "Hide Armor +2", "Hide Armor +3",
    "Leather Armor +1", "Leather Armor +2", "Leather Armor +3",
    "Padded Armor +1", "Padded Armor +2", "Padded Armor +3",
    "Plate Armor +1", "Plate Armor +2", "Plate Armor +3",
    "Ring Mail Armor +1", "Ring Mail Armor +2", "Ring Mail Armor +3",
    "Scale Mail Armor +1", "Scale Mail Armor +2", "Scale Mail Armor +3",
    "Splint Armor +1", "Splint Armor +2", "Splint Armor +3",
    "Studded Leather Armor +1", "Studded Leather Armor +2", "Studded Leather Armor +3",
    
    # ===== RESISTANCE ARMOR =====
    # Single damage type resistance (basic elemental protection)
    "Armor of Acid Resistance",
    "Armor of Cold Resistance", 
    "Armor of Fire Resistance",
    "Armor of Force Resistance",
    "Armor of Lightning Resistance",
    "Armor of Necrotic Resistance",
    "Armor of Poison Resistance",
    "Armor of Psychic Resistance",
    "Armor of Radiant Resistance",
    "Armor of Thunder Resistance"
]

armor_type_names = [
    "Padded Armor", "Leather Armor", "Studded Leather Armor",
    "Hide Armor", "Chain Shirt Armor", "Scale Mail Armor",
    "Breastplate Armor", "Half Plate Armor",
    "Ring Mail Armor", "Chain Mail Armor", "Splint Armor", "Plate Armor"
]

resistance_type_names = [
    "Acid", "Cold", "Fire", "Force", "Lightning",
    "Necrotic", "Poison", "Psychic", "Radiant", "Thunder"
]


# Always available basic magic items for general availability
def manually_inserted_items() -> list[dict]:
    return [
        create_item(
            name="+1 Weapon",
            description="You have a +1 bonus to attack and damage rolls made with this magic weapon.",
            price="1000 gp",
            rarity=init_UNCOMMON,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            # variants=[name for name in excluded_item_names if name.endswith("+1") and "Armor" not in name]
        ),
        create_item(
            name="+2 Weapon",
            description="You have a +2 bonus to attack and damage rolls made with this magic weapon.",
            price="4000 gp",
            rarity=init_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            # variants=[name for name in excluded_item_names if name.endswith("+2") and "Armor" not in name]
        ),
        create_item(
            name="+3 Weapon",
            description="You have a +3 bonus to attack and damage rolls made with this magic weapon.",
            price="16000 gp",
            rarity=init_VERY_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            # variants=[name for name in excluded_item_names if name.endswith("+3") and "Armor" not in name]
        ),
        create_item(
            name="+1 Armor",
            description="You have a +1 bonus to AC while wearing this armor.",
            price="1500 gp",
            rarity=init_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            variants=[name for name in excluded_item_names if name.endswith("+1") and "Armor" in name]
        ),
        create_item(
            name="+2 Armor",
            description="You have a +2 bonus to AC while wearing this armor.",
            price="6000 gp",
            rarity=init_VERY_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            variants=[name for name in excluded_item_names if name.endswith("+2") and "Armor" in name]
        ),
        create_item(
            name="+3 Armor",
            description="You have a +3 bonus to AC while wearing this armor.",
            price="24000 gp",
            rarity=init_LEGENDARY,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            variants=[name for name in excluded_item_names if name.endswith("+3") and "Armor" in name]
        ),
        create_item(
            name="+1 Shield",
            description="While holding this Shield, you have a bonus to Armor Class determined by the Shield’s rarity, in addition to the Shield’s normal bonus to AC."
                        "\nShields require the Utilize action to Don or Doff. You gain the Armor Class benefit of a Shield only if you have training with it.",
            price="1500 gp",
            rarity=init_UNCOMMON,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True
        ),
        create_item(
            name="+2 Shield",
            description="While holding this Shield, you have a bonus to Armor Class determined by the Shield’s rarity, in addition to the Shield’s normal bonus to AC."
                        "\nShields require the Utilize action to Don or Doff. You gain the Armor Class benefit of a Shield only if you have training with it.",
            price="6000 gp",
            rarity=init_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True
        ),
        create_item(
            name="+3 Shield",
            description="While holding this Shield, you have a bonus to Armor Class determined by the Shield’s rarity, in addition to the Shield’s normal bonus to AC."
                        "\nShields require the Utilize action to Don or Doff. You gain the Armor Class benefit of a Shield only if you have training with it.",
            price="24000 gp",
            rarity=init_VERY_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True
        ),
        create_item(
            name="Armor of Resistance",
            description="You have Resistance to one type of damage while you wear this armor. The DM chooses the type or determines it randomly by rolling on the following table.\n"
                        "**d10** | **Damage Type**\n"
                        "   1    | Acid\n"
                        "   2    | Cold\n"
                        "   3    | Fire\n"
                        "   4    | Force\n"
                        "   5    | Lightning\n"
                        "   6    | Necrotic\n"
                        "   7    | Poison\n"
                        "   8    | Psychic\n"
                        "   9    | Radiant\n"
                        "  10    | Thunder\n",
            price="6000 gp",
            rarity=init_RARE,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=False,
            variants=[f"{armor} of {res} Resistance" for armor in armor_type_names for res in resistance_type_names]
        ),
        create_item(
            name="Potion of Resistance",
            description="When you drink this potion, you have Resistance to one type of damage for 1 hour. The DM chooses the type or determines it randomly by rolling on the following table.\n"
                        "**d10** | **Damage Type**\n"
                        "   1    | Acid\n"
                        "   2    | Cold\n"
                        "   3    | Fire\n"
                        "   4    | Force\n"
                        "   5    | Lightning\n"
                        "   6    | Necrotic\n"
                        "   7    | Poison\n"
                        "   8    | Psychic\n"
                        "   9    | Radiant\n"
                        "  10    | Thunder\n",
            price="300 gp",
            rarity=init_UNCOMMON,
            rarity_level=init_TYPE_MINOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=False
        ),
        create_item(
            name="Armor of Gleaming",
            description="This armor never gets dirty.",
            price="50 gp",
            rarity=init_COMMON,
            rarity_level=init_TYPE_MAJOR,
            attunement=False,
            consumable=False,
            official=True,
            banned=False,
            always_available=True,
            variants=[f"{armor} of Gleaming" for armor in armor_type_names]
        ),
    ]


def create_item(
        name: str,
        description: str,
        price: str,
        rarity: str,
        rarity_level: str,
        attunement: bool,
        consumable: bool,
        official: bool,
        banned: bool,
        always_available: bool,
        variants: list[str] = None
) -> dict:
    item: dict = {
        ITEM_FIELD_NAME: name,
        ITEM_FIELD_DESCRIPTION: description,
        ITEM_FIELD_PRICE: price,
        ITEM_FIELD_RARITY: rarity,
        ITEM_FIELD_RARITY_LEVEL: rarity_level,
        ITEM_FIELD_ATTUNEMENT: attunement,
        ITEM_FIELD_CONSUMABLE: consumable,
        ITEM_FIELD_OFFICIAL: official,
        ITEM_FIELD_BANNED: banned,
        ITEM_FIELD_ALWAYS_AVAILABLE: always_available
    }
    if variants is not None:
        item[ITEM_FIELD_VARIANTS] = variants
    return item
