from provider import charactersprovider, itemsprovider
from util.itemutils import *
from model.player import Player
from model.character import Character
from model.inventoryitem import InventoryItem
from model.characterclass import CharacterClass
from model.addsessiondata import AddSessionData
from model.addplayerdata import AddPlayerData
from model.addcharacterdata import AddCharacterData
from model.inventorymessage import InventoryMessage
from model.reserveditemmessage import ReservedItemMessage
from model.rarity import rarity_strings_to_rarity, Rarity
from model.playerstatus import PlayerStatus
from model.playerrole import PlayerRole
from model.tokenrarity import TokenRarity
from model.tokenconversionresult import TokenConversionResult
from model.classlevelswapcost import ClassLevelSwapCost
from model.classlevelswaperror import ClassLevelSwapError
from typing import Optional
from datetime import datetime
from util import charactersutils, tokenutils
from util.utils import CHARACTER_TIER_RARE, CHARACTER_TIER_VERY_RARE, CHARACTER_TIER_LEGENDARY, RARE, VERY_RARE, LEGENDARY, TYPE_MAJOR, TYPE_MINOR
import util.utils as utils

DUMMY_ITEM_DESCRIPTION = "*dummy item has no description*"


def update_character_status(player_id, character_name: str, status: str) -> bool:
    if not charactersutils.is_character_status_valid(status):
        return False
    player: Player = charactersprovider.get_player(player_id)
    character: Character = find_character_or_throw(player, character_name)
    character.status = status
    charactersprovider.add_or_update_player(player)
    return True


def subtract_player_tokens_for_rarity(player_id, rarity: str, rarity_level: str) -> bool:
    player: Player = charactersprovider.get_player(player_id)
    tokens_to_subtract = utils.tokens_per_rarity_number(rarity, rarity_level)
    available_tokens = player.get_tokens_with_rarity_string(rarity)
    if tokens_to_subtract <= available_tokens:
        player.set_tokens_with_rarity_string(rarity, available_tokens - tokens_to_subtract)
        charactersprovider.add_or_update_player(player)
        return True
    return False


def add_dummy_item_to_inventory(player_id, item_name, item_rarity, item_rarity_level, sellable: bool) -> bool:
    rarity = rarity_strings_to_rarity(item_rarity, item_rarity_level)
    if rarity is None:
        return False
    new_item = InventoryItem(
        name=item_name,
        description=DUMMY_ITEM_DESCRIPTION,
        price="*dummy item has no price in gold*",
        rarity=rarity,
        attunement=True,
        consumable=False,
        official=False,
        banned=True,
        always_available=False,
        quantity=1,
        index=0,
        sellable=sellable
    )
    new_item.item_id = itemsprovider.get_or_create_dummy_item_id(new_item)
    add_single_quantity_item_to_inventory(player_id=player_id, new_item=new_item)
    return True


def is_same_item(item: Item, other_item: Item) -> bool:
    if item.item_id is None or other_item.item_id is None:
        # A copy that is still in the old format has no id. Its name decides which row it will refer to.
        return item.name.casefold() == other_item.name.casefold()
    return item.item_id == other_item.item_id


def stacks_with(item: InventoryItem, other_item: InventoryItem) -> bool:
    """Whether two copies share one inventory entry. The rarity counts, because the entry is refunded at it."""
    return is_same_item(item, other_item) and item.sellable == other_item.sellable \
        and item.variant == other_item.variant and item.rarity == other_item.rarity


def add_single_quantity_item_to_inventory(player_id, new_item: InventoryItem):
    player: Player = charactersprovider.get_player(player_id)
    if player.inventory is None:
        player.inventory = list()
    for item in player.inventory:
        if stacks_with(new_item, item):
            # Only the first one: some inventories hold the same item in two entries.
            item.quantity += 1
            break
    else:
        new_item.index = len(player.inventory) + 1
        new_item.quantity = 1
        player.inventory.append(new_item)
    charactersprovider.add_or_update_player(player)


def get_inventory_strings(player_id) -> list[dict[int, str]]:
    player = charactersprovider.get_player(player_id)
    if fix_inventory(player):
        # refresh player reference if there were changes
        player = charactersprovider.get_player(player_id)
    inventory = player.inventory or []
    inventory_string = f'# Inventory\n' \
                       f'{tokens_string(player)}\n\n'
    count = 0
    count_to_string = list()
    for item in inventory:
        count += 1
        inventory_string += get_inventory_item_row_string(magic_item=item)
        if count % 20 == 0 or count == len(inventory):
            count_to_string.append({20 if count % 20 == 0 else count % 20: inventory_string})
            inventory_string = ""
    return count_to_string


def get_reserved_item_string(player_id) -> Optional[str]:
    item_string: Optional[str] = None
    player = charactersprovider.get_player(player_id)
    item = player.reserved_items[0] if len(player.reserved_items) > 0 else None
    if item:
        item_string = get_reserved_item_message(item)
    return item_string


def set_inventory_messages(player_id, inventory_messages: list[InventoryMessage]):
    player = charactersprovider.get_player(player_id)
    player.inventory_messages = inventory_messages
    charactersprovider.add_or_update_player(player)


def set_reserved_item_message(player_id, reserved_item_message_id):
    player = charactersprovider.get_player(player_id)
    player.reserved_items_messages = [ReservedItemMessage(beginning_index=1, message_id=reserved_item_message_id)]
    charactersprovider.add_or_update_player(player)


def remove_reserved_item_and_message(player_id):
    player = charactersprovider.get_player(player_id)
    player.reserved_items = list()
    player.reserved_items_messages = list()
    charactersprovider.add_or_update_player(player)


def get_inventory_messages(player_id) -> list[InventoryMessage]:
    return charactersprovider.get_player(player_id).inventory_messages


def get_reserved_items_messages(player_id) -> list[ReservedItemMessage]:
    return charactersprovider.get_player(player_id).reserved_items_messages


def get_inventory_item_by_reaction_index(item_index_relative, message_id, player_id) -> Optional[InventoryItem]:
    player = charactersprovider.get_player(player_id)
    for inventory_message in player.inventory_messages:
        if inventory_message.message_id == message_id:
            item_index = inventory_message.beginning_index + (item_index_relative - 1)
            try:
                return get_item_from_inventory(player, item_index)
            except ValueError:
                return None
    raise ValueError("Inventory message not found.")


def refresh_inventory_by_id_if_needed(player_id) -> bool:
    return refresh_inventory_if_needed(charactersprovider.get_player(player_id))


def refresh_inventory_if_needed(player: Player) -> bool:
    last_item = None
    needs_refresh = False
    for item in player.inventory or []:
        if last_item is not None:
            difference = item.index - last_item.index
            if difference != 1:
                needs_refresh = True
                break
        last_item = item
    if needs_refresh:
        new_index = 1
        for item in player.inventory:
            item.index = new_index
            new_index += 1
    return needs_refresh


def fix_inventory(player: Player) -> bool:
    if refresh_inventory_if_needed(player):
        charactersprovider.add_or_update_player(player)
        return True
    return False


def get_item_from_inventory(player: Player, item_index) -> InventoryItem:
    inventory = player.inventory or []
    for item in inventory:
        if item.index == item_index:
            return item
    raise ValueError("Item was not found")


def get_item_from_inventory_by_id(player_id, item_index) -> InventoryItem:
    return get_item_from_inventory(charactersprovider.get_player(player_id), item_index)


def refund_item_by_index(player_id, item_index: int) -> str:
    item: InventoryItem = get_item_from_inventory_by_id(player_id, item_index)
    if not item.sellable:
        return ""
    player: Player = charactersprovider.get_player(player_id)
    subtracted = subtract_item_from_inventory(player, item)
    if subtracted:
        add_tokens_to_player_for_rarity(player, item.rarity.rarity, item.rarity.rarity_level)
        charactersprovider.add_or_update_player(player)
        return item.name
    return ""


def remove_item_by_index(player_id, item_index: int) -> bool:
    item: InventoryItem = get_item_from_inventory_by_id(player_id, item_index)
    player: Player = charactersprovider.get_player(player_id)
    subtracted = subtract_item_from_inventory(player, item)
    if subtracted:
        charactersprovider.add_or_update_player(player)
    return subtracted


def set_item_current_holder(player_id, item_index: int, holder_name: str) -> bool:
    player: Player = charactersprovider.get_player(player_id)
    item: InventoryItem = get_item_from_inventory(player, item_index)
    item.current_holder = holder_name
    charactersprovider.add_or_update_player(player)
    return True


def subtract_item_from_inventory(player: Player, item: InventoryItem) -> bool:
    subtracted = False
    removed = False
    list_index = 0
    for inventory_item in player.inventory or []:
        if inventory_item.index == item.index:
            inventory_item.quantity -= 1
            if inventory_item.quantity <= 0:
                player.inventory.pop(list_index)
                removed = True
            subtracted = True
            break
        list_index += 1
    if subtracted:
        if removed:
            new_item_index = 1
            for remaining_item in player.inventory:
                remaining_item.index = new_item_index
                new_item_index += 1
        return True
    return False


def add_player_tokens_for_rarity(player_id, rarity: str, rarity_level: str) -> bool:
    player: Player = charactersprovider.get_player(player_id)
    add_tokens_to_player_for_rarity(player, rarity, rarity_level)
    charactersprovider.add_or_update_player(player)
    return True


def add_tokens_to_player_for_rarity(player: Player, rarity: str, rarity_level: str):
    tokens_to_add = utils.tokens_per_rarity_number(rarity, rarity_level)
    tokens_to_add = utils.original_token_price_to_refund_price(tokens_to_add)
    current_tokens = player.get_tokens_with_rarity_string(rarity)
    player.set_tokens_with_rarity_string(rarity, current_tokens + tokens_to_add)


def get_detailed_player_message(player_id) -> str:
    player: Player = charactersprovider.get_player(player_id)
    level = player.player_level
    player_string = f'# Player: {player.name}\n' \
                    f'**Player level:** {level} - {player.sessions_on_this_level}/6 to level {level + 1}\n' \
                    f'{tokens_string(player)}'
    characters_string = '\n**Characters:**\n'
    for character in player.characters:
        characters_string += f'{charactersutils.status_emoji(character.status)} ' \
                             f'{get_character_row_string(character, detailed=True)}\n'
    return f'{player_string}{characters_string}'


def tokens_string(player: Player) -> str:
    return f'**Tokens:** {player.common_tokens} common, ' \
           f'{player.uncommon_tokens} uncommon, ' \
           f'{player.rare_tokens} rare, ' \
           f'{player.very_rare_tokens} very rare, ' \
           f'{player.legendary_tokens} legendary'


def get_up_to_date_player_message(player_id) -> str:
    player: Player = charactersprovider.get_player(player_id)
    level = player.player_level
    player_string = f'# Player: {player.name} <@{player.player_id}>\n' \
                    f'**Player level:** {level} - {player.sessions_on_this_level}/6 to level {level + 1}\n'
    characters_string = '\n**Characters:**\n'
    hidden_characters_count = 0
    for character in player.characters:
        if character.status == charactersutils.CHARACTER_STATUS_ACTIVE:
            characters_string += f'* {get_character_row_string(character, detailed=False)}\n'
        else:
            hidden_characters_count += 1
    if hidden_characters_count > 0:
        string_based_on_number = 'character is' if hidden_characters_count == 1 else 'characters are'
        characters_string += f'*({hidden_characters_count} {string_based_on_number} hidden)*'
    return f'{player_string}{characters_string}'


def get_character_row_string(character: Character, detailed: bool) -> str:
    character_string = f'{character.character_name} (level **{character.character_level}**) - '
    class_index = 0
    for character_class in character.classes:
        character_string += f'{character_class.class_name} {character_class.level}'
        if class_index != len(character.classes) - 1:
            character_string += ' - '
        class_index += 1
    if character.character_level < character.max_level:
        character_level = character.character_level
        current_sessions = character.sessions_on_this_level
        games_to_next_level = utils.sessions_to_next_level(character_level, character.leveling_rate) - current_sessions
        game_word = 'game' if games_to_next_level == 1 else 'games'
        character_string += f' - {games_to_next_level} {game_word} to next level'
    if detailed:
        character_string += f' - Last DM: {character.last_dm}'
    return character_string


def remove_session(player_id_to_data: dict[str, AddSessionData]) -> bool:
    player_ids = list(player_id_to_data.keys())
    players: list[Player] = charactersprovider.get_players(player_ids, include_inventory=False)
    if len(players) != len(player_ids):
        raise Exception("Invalid player data provided.")
    for player in players:
        if player.sessions_on_this_level == 0:
            player.player_level -= 1
            player.sessions_on_this_level = 5
        else:
            player.sessions_on_this_level -= 1
        for character in player.characters:
            # find character
            if character.character_name == player_id_to_data[player.player_id].character_name:
                if character.character_level == 1:
                    raise Exception(f"Level 1 character {character.character_name} cannot lose a session.")
                # determine level before previous session
                should_remove_level = character.sessions_on_this_level == 0
                previous_level = (character.character_level - 1) if should_remove_level else character.character_level
                character.character_level = previous_level
                # re-adjust current sessions
                current_sessions = (utils.sessions_to_next_level(
                    previous_level, character.leveling_rate
                ) if should_remove_level else character.sessions_on_this_level) - 1
                character.sessions_on_this_level = current_sessions
                # de-assign tokens
                player.common_tokens -= get_common_tokens(previous_level)
                player.uncommon_tokens -= get_uncommon_tokens(previous_level)
                player.rare_tokens -= get_rare_tokens(previous_level)
                player.very_rare_tokens -= get_very_rare_tokens(previous_level)
                player.legendary_tokens -= get_legendary_tokens(previous_level)
                if should_remove_level:
                    # determine class to remove level from
                    default_class = ''
                    default_class_level = -1
                    class_counter = 0
                    total_classes = len(character.classes)
                    has_class_param = player_id_to_data[player.player_id].class_name is not None
                    class_param = '' if not has_class_param else player_id_to_data[player.player_id].class_name
                    for character_class in character.classes:
                        class_counter += 1
                        if character_class.class_name == class_param:
                            character_class.level -= 1
                            if character_class.level == 0:
                                # remove class from character
                                class_index = utils.find_index(
                                    character.classes,
                                    lambda it: it.class_name == character_class.class_name
                                )
                                character.classes.pop(class_index)
                                break
                        if character_class.is_primary:
                            default_class = character_class.class_name
                            default_class_level = character_class.level
                        if class_counter == total_classes:
                            if len(class_param) != 0:
                                raise Exception(f"Class was not found: {class_param}")
                            if default_class_level < 2:
                                raise Exception(f"Default class of level 1 cannot be removed.")
                            # remove level from default class
                            default_class_index = utils.find_index(
                                character.classes,
                                lambda it: it.class_name == default_class
                            )
                            default_class_object = character.classes[default_class_index]
                            default_class_object.level -= 1
    # upload in database
    charactersprovider.add_or_update_players(players)
    return True


def add_session(player_id_to_data: dict[str, AddSessionData]) -> bool:
    player_ids = list(player_id_to_data.keys())
    players: list[Player] = charactersprovider.get_players(player_ids, include_inventory=False)
    if len(players) != len(player_ids):
        raise Exception("Invalid player data provided.")
    dungeon_master = None
    # Find dungeon master
    for potential_dm in players:
        if player_id_to_data[potential_dm.player_id].is_dm:
            dungeon_master = potential_dm
            break
    session_timestamp = int(datetime.now().timestamp())
    for player in players:
        player.last_played = session_timestamp
        if player.sessions_on_this_level == 5:
            player.player_level += 1
            player.sessions_on_this_level = 0
        else:
            player.sessions_on_this_level += 1
        character_loop_index = 0
        for character in player.characters:
            if character.character_name == player_id_to_data[player.player_id].character_name:
                # assign tokens
                player.common_tokens += get_common_tokens(character.character_level)
                player.uncommon_tokens += get_uncommon_tokens(character.character_level)
                player.rare_tokens += get_rare_tokens(character.character_level)
                player.very_rare_tokens += get_very_rare_tokens(character.character_level)
                player.legendary_tokens += get_legendary_tokens(character.character_level)
                character.sessions_on_this_level += 1
                # level up if needed
                if character.character_level < character.max_level:
                    sessions_needed_for_next_level = utils.sessions_to_next_level(
                        character.character_level, character.leveling_rate)
                    should_level_up = character.sessions_on_this_level >= sessions_needed_for_next_level
                    leveled_up = False
                    if should_level_up:
                        old_character_tier = utils.character_level_to_tier(character.character_level)
                        highest_tier_before_level_up = get_highest_tier(player)
                        character.character_level += 1
                        # assign token bundles if needed
                        new_character_tier = utils.character_level_to_tier(character.character_level)
                        last_bundle_tier = get_last_bundle_tier(player)
                        if (last_bundle_tier < new_character_tier != old_character_tier and
                                highest_tier_before_level_up < new_character_tier):
                            if new_character_tier == CHARACTER_TIER_RARE:
                                rare_major: Rarity = rarity_strings_to_rarity(RARE, TYPE_MAJOR)
                                player.rare_tokens += utils.tokens_per_rarity_number(
                                    rare_major.rarity, rare_major.rarity_level)
                                player.last_bundle_rarity = rare_major
                            elif new_character_tier == CHARACTER_TIER_VERY_RARE:
                                very_rare_major: Rarity = rarity_strings_to_rarity(VERY_RARE, TYPE_MAJOR)
                                player.very_rare_tokens += utils.tokens_per_rarity_number(
                                    very_rare_major.rarity, very_rare_major.rarity_level)
                                player.last_bundle_rarity = very_rare_major
                            elif new_character_tier == CHARACTER_TIER_LEGENDARY:
                                legendary_minor: Rarity = rarity_strings_to_rarity(LEGENDARY, TYPE_MINOR)
                                player.legendary_tokens += utils.tokens_per_rarity_number(
                                    legendary_minor.rarity, legendary_minor.rarity_level)
                                player.last_bundle_rarity = legendary_minor
                        # proceed with level up
                        character.sessions_on_this_level = 0
                        class_index = 0
                        for character_class in character.classes:
                            is_last_class = class_index == (len(character.classes) - 1)
                            has_class_param = player_id_to_data[player.player_id].class_name is not None
                            class_param = '' if not has_class_param else player_id_to_data[player.player_id].class_name
                            if has_class_param and class_param == character_class.class_name:
                                character_class.level += 1
                                leveled_up = True
                            elif has_class_param and is_last_class:
                                add_class_to_character_data(character, {class_param: 1}, False)
                                leveled_up = True
                            elif character_class.is_primary and not has_class_param:
                                character_class.level += 1
                                leveled_up = True
                            if leveled_up:
                                break
                            class_index += 1
                    if not leveled_up and should_level_up:
                        raise Exception("Invalid character class name provided.")
                    # assign last DM
                    if player.player_id != dungeon_master.player_id:
                        character.last_dm = dungeon_master.name
                break
            character_loop_index += 1
            if character_loop_index > (len(player.characters) - 1):
                raise Exception(f"Character name not found for player {player.name}")
    # upload in database
    charactersprovider.add_or_update_players(players)
    return True


def add_missing_bundles(player_id) -> bool:
    player = charactersprovider.get_player(player_id)
    last_bundle_tier = get_last_bundle_tier(player)
    highest_tier = get_highest_tier(player)
    
    bundles_added = False
    
    # Award bundles in sequence from lowest to highest tier
    # Check if player should have received rare bundle (tier 2)
    if highest_tier >= CHARACTER_TIER_RARE and last_bundle_tier < CHARACTER_TIER_RARE:
        rare_major: Rarity = rarity_strings_to_rarity(RARE, TYPE_MAJOR)
        player.rare_tokens += utils.tokens_per_rarity_number(
            rare_major.rarity, rare_major.rarity_level)
        player.last_bundle_rarity = rare_major
        bundles_added = True
    
    # Check if player should have received very rare bundle (tier 3)
    if highest_tier >= CHARACTER_TIER_VERY_RARE and last_bundle_tier < CHARACTER_TIER_VERY_RARE:
        very_rare_major: Rarity = rarity_strings_to_rarity(VERY_RARE, TYPE_MAJOR)
        player.very_rare_tokens += utils.tokens_per_rarity_number(
            very_rare_major.rarity, very_rare_major.rarity_level)
        player.last_bundle_rarity = very_rare_major
        bundles_added = True
    
    # Check if player should have received legendary bundle (tier 4)
    if highest_tier >= CHARACTER_TIER_LEGENDARY and last_bundle_tier < CHARACTER_TIER_LEGENDARY:
        legendary_minor: Rarity = rarity_strings_to_rarity(LEGENDARY, TYPE_MINOR)
        player.legendary_tokens += utils.tokens_per_rarity_number(
            legendary_minor.rarity, legendary_minor.rarity_level)
        player.last_bundle_rarity = legendary_minor
        bundles_added = True
    
    if bundles_added:
        charactersprovider.add_or_update_player(player)
    
    return bundles_added


def get_last_bundle_tier(player: Player) -> int:
    return -1 if not player.last_bundle_rarity else utils.rarity_to_tier(player.last_bundle_rarity.rarity)


def get_highest_tier(player: Player) -> int:
    highest_tier: int = -1
    for character in player.characters:
        if highest_tier == -1:
            highest_tier = utils.character_level_to_tier(character.character_level)
        else:
            character_tier = utils.character_level_to_tier(character.character_level)
            if character_tier > highest_tier:
                highest_tier = character_tier
    return highest_tier


def add_player(add_player_data: AddPlayerData) -> bool:
    charactersprovider.add_or_update_player(
        Player(
            player_id=add_player_data.player_id,
            name=add_player_data.player_name,
            player_role=PlayerRole.Regular,
            player_status=PlayerStatus.Active,
            player_level=1,
            sessions_on_this_level=0,
            common_tokens=0,
            uncommon_tokens=0,
            rare_tokens=0,
            very_rare_tokens=0,
            legendary_tokens=0,
            last_bundle_rarity=None,
            last_played=0,
            characters=[Character(
                character_name=add_player_data.character_name,
                character_level=1,
                max_level=charactersutils.MAX_LEVEL_CAP,
                classes=[CharacterClass(
                    class_name=add_player_data.class_name,
                    level=1,
                    is_primary=True
                )],
                last_dm="no one yet",
                sessions_on_this_level=0,
                status=charactersutils.CHARACTER_STATUS_ACTIVE,
                leveling_rate=add_player_data.leveling_rate if add_player_data.leveling_rate is not None else 2.0,
                level_swaps=0
            )],
            inventory=list[InventoryItem](),
            reserved_items=list[Item](),
            inventory_messages=list(),
            reserved_items_messages=list()
        )
    )
    return True


def add_character(add_character_data: AddCharacterData) -> bool:
    player: Player = charactersprovider.get_player(add_character_data.player_id)
    new_character = Character(
        character_name=add_character_data.character_name,
        character_level=add_character_data.character_level,
        max_level=charactersutils.MAX_LEVEL_CAP,
        classes=list[CharacterClass](),
        last_dm='no one yet',
        sessions_on_this_level=0,
        status=charactersutils.CHARACTER_STATUS_ACTIVE,
        leveling_rate=add_character_data.leveling_rate if add_character_data.leveling_rate is not None else 1.0,
        level_swaps=0
    )
    classes_to_level = dict()
    for class_data in add_character_data.classes_data:
        classes_to_level[class_data.class_name] = class_data.class_level
    add_class_to_character_data(new_character, classes_to_level, True)
    if player.characters is None:
        player.characters = []
    player.characters.append(new_character)
    charactersprovider.add_or_update_player(player)
    return True


def delete_character(player_id, character_name) -> bool:
    player: Player = charactersprovider.get_player(player_id)
    index = -1
    for character in player.characters or []:
        index += 1
        if character.character_name == character_name:
            player.characters.pop(index)
            break
    charactersprovider.add_or_update_player(player)
    return True


def change_character_name(player_id, old_name, new_name) -> bool:
    player: Player = charactersprovider.get_player(player_id)
    character = find_character_or_throw(player, old_name)
    character.character_name = new_name
    charactersprovider.add_or_update_player(player)
    return True


def swap_class_levels(player_id, character_name, class_to_remove_from, class_to_add_to,
                      number_of_swaps) -> bool:
    player = charactersprovider.get_player(player_id)
    result = _swap_class_levels(player, character_name, class_to_remove_from, class_to_add_to,
                                number_of_swaps)
    charactersprovider.add_or_update_player(player)
    return result


def calculate_class_level_swap_cost(player_id, character_name, class_to_remove_from, class_to_add_to,
                                    number_of_swaps) -> ClassLevelSwapCost:
    player = charactersprovider.get_player(player_id)
    if not player:
        raise ValueError('Player not found.')
    # The evaluated player is discarded, so nothing this call touches is ever written to the database.
    return _evaluate_class_level_swap(player, character_name, class_to_remove_from, class_to_add_to,
                                      number_of_swaps)


def buy_class_level_swaps(player_id, character_name, class_to_remove_from, class_to_add_to,
                          number_of_swaps) -> ClassLevelSwapCost:
    player = charactersprovider.get_player(player_id)
    if not player:
        raise ValueError('Player not found.')
    result = _evaluate_class_level_swap(player, character_name, class_to_remove_from, class_to_add_to,
                                        number_of_swaps)
    # The evaluator already applied the swaps in memory; persist them only if the player can also pay.
    if result.can_swap_levels and result.has_enough_tokens:
        character = find_character_or_throw(player, character_name)
        player.common_tokens -= result.cost
        character.level_swaps += number_of_swaps
        charactersprovider.add_or_update_player(player)
    return result


def _evaluate_class_level_swap(player: Player, character_name, class_to_remove_from, class_to_add_to,
                               number_of_swaps) -> ClassLevelSwapCost:
    # Writes nothing to the database, but does apply the swaps to the given in-memory player when they are
    # possible, so a caller that intends to persist them can reuse this player instead of swapping twice.
    character = find_character_or_throw(player, character_name)
    previous_swaps = character.level_swaps
    available_common_tokens = player.common_tokens
    cost = charactersutils.class_level_swap_cost(previous_swaps, number_of_swaps)
    try:
        # _swap_class_levels signals a swap that is not possible by raising ClassLevelSwapError, never
        # by returning False. Any other exception is a bug and must not reach the caller disguised as
        # an impossible swap, so it is left to propagate.
        can_swap_levels = _swap_class_levels(player, character_name, class_to_remove_from,
                                             class_to_add_to, number_of_swaps)
    except ClassLevelSwapError:
        can_swap_levels = False
    return ClassLevelSwapCost(
        cost=cost,
        previous_swaps=previous_swaps,
        number_of_swaps=number_of_swaps,
        available_common_tokens=available_common_tokens,
        has_enough_tokens=available_common_tokens >= cost,
        can_swap_levels=can_swap_levels
    )


def _swap_class_levels(player: Player, character_name, class_to_remove_from, class_to_add_to,
                       number_of_swaps) -> bool:
    if number_of_swaps <= 0:
        raise ValueError('Number of swaps must be a positive number.')
    for _ in range(number_of_swaps):
        _swap_one_class_level(player, character_name, class_to_remove_from, class_to_add_to)
    return True


def _swap_one_class_level(player: Player, character_name, class_to_remove_from, class_to_add_to):
    if class_to_remove_from == class_to_add_to:
        raise ClassLevelSwapError("Class to remove from and class to add to must be different.")
    character = find_character_or_throw(player, character_name)
    was_level_removed = False
    was_level_added = False
    should_delete_removed_class = False
    for character_class in character.classes:
        if character_class.class_name == class_to_remove_from:
            character_class.level -= 1
            was_level_removed = True
            if character_class.level == 0:
                should_delete_removed_class = True
        elif character_class.class_name == class_to_add_to:
            character_class.level += 1
            was_level_added = True
    if not was_level_removed:
        raise ClassLevelSwapError("Class to remove from was not found.")
    if should_delete_removed_class:
        # find_index returns -1 when nothing matches, so a plain None check would pop the last class.
        remove_index = utils.find_index(character.classes, lambda it: it.class_name == class_to_remove_from)
        if remove_index >= 0:
            character.classes.pop(remove_index)
    if not was_level_added:
        add_class_to_character_data(character, {class_to_add_to: 1}, False)
    if character.classes and not any(c.is_primary for c in character.classes):
        character.classes[0].is_primary = True


def find_character_or_throw(player: Player, character_name) -> Character:
    for character in player.characters or []:
        if character.character_name == character_name:
            return character
    raise ValueError("Character not found.")


def add_class_to_character_data(character: Character, classes_to_levels: dict, is_first_primary: bool):
    is_primary = is_first_primary
    for class_name in classes_to_levels:
        if not in_range(classes_to_levels[class_name], 1, 20):
            raise Exception('Class level is not in range.')
        elif len(class_name) == 0:
            raise Exception('Class name is empty.')
        new_character_class: CharacterClass = CharacterClass(
            class_name=class_name,
            level=classes_to_levels[class_name],
            is_primary=is_primary
        )
        if is_primary:
            is_primary = False
        character.classes.append(new_character_class)


def get_player_reserved_item(player_id) -> Optional[Item]:
    player = charactersprovider.get_player(player_id)
    if len(player.reserved_items) > 0:
        return player.reserved_items[0]
    else:
        return None


def set_reserved_item(player_id, item: Item) -> bool:
    item_copy = copy.deepcopy(item)
    player = charactersprovider.get_player(player_id)
    player.reserved_items = [item_copy]
    charactersprovider.add_or_update_player(player)
    return True


def change_player_id(old_id, new_id):
    old_id_str = str(old_id)
    new_id_str = str(new_id)
    player_data = charactersprovider.get_player(old_id_str)
    player_data.player_id = new_id_str
    charactersprovider.add_or_update_player(player_data)
    charactersprovider.delete_player(old_id_str)


def is_admin(player_id) -> bool:
    return charactersprovider.get_player(player_id).player_role == PlayerRole.Admin


def is_at_least_moderator(player_id) -> bool:
    player_role = charactersprovider.get_player(player_id).player_role
    return player_role == PlayerRole.Moderator or player_role == PlayerRole.Admin


def is_at_least_regular(player_id) -> bool:
    player_role = charactersprovider.get_player(player_id).player_role
    return player_role == PlayerRole.Regular or player_role == PlayerRole.Moderator or player_role == PlayerRole.Admin


def change_role(player_id, new_player_role: PlayerRole) -> bool:
    player = charactersprovider.get_player(player_id)
    player.player_role = new_player_role
    charactersprovider.add_or_update_player(player)
    return True


def change_status(player_id, new_player_status: PlayerStatus) -> bool:
    player = charactersprovider.get_player(player_id)
    player.player_status = new_player_status
    charactersprovider.add_or_update_player(player)
    return True


def do_token_conversion(
        player_id,
        value: int,
        from_rarity: TokenRarity,
        to_rarity: TokenRarity
) -> Optional[TokenConversionResult]:
    conversion_result: Optional[TokenConversionResult] = tokenutils.calculate_token_conversion(
        value=value,
        from_rarity=from_rarity,
        to_rarity=to_rarity
    )
    if conversion_result:
        player = charactersprovider.get_player(player_id)
        if from_rarity == TokenRarity.Common:
            player.common_tokens -= conversion_result.subtracted
            if player.common_tokens < 0:
                return None
        elif from_rarity == TokenRarity.Uncommon:
            player.uncommon_tokens -= conversion_result.subtracted
            if player.uncommon_tokens < 0:
                return None
        elif from_rarity == TokenRarity.Rare:
            player.rare_tokens -= conversion_result.subtracted
            if player.rare_tokens < 0:
                return None
        elif from_rarity == TokenRarity.VeryRare:
            player.very_rare_tokens -= conversion_result.subtracted
            if player.very_rare_tokens < 0:
                return None
        elif from_rarity == TokenRarity.Legendary:
            player.legendary_tokens -= conversion_result.subtracted
            if player.legendary_tokens < 0:
                return None

        if to_rarity == TokenRarity.Common:
            player.common_tokens += conversion_result.added
        elif to_rarity == TokenRarity.Uncommon:
            player.uncommon_tokens += conversion_result.added
        elif to_rarity == TokenRarity.Rare:
            player.rare_tokens += conversion_result.added
        elif to_rarity == TokenRarity.VeryRare:
            player.very_rare_tokens += conversion_result.added
        elif to_rarity == TokenRarity.Legendary:
            player.legendary_tokens += conversion_result.added

        charactersprovider.add_or_update_player(player)

    return conversion_result


def set_character_max_level(player_id, character_name: str, max_level: int):
    player = charactersprovider.get_player(player_id)
    character = find_character_or_throw(player, character_name)
    max_level_int = int(max_level)
    max_level_cap = charactersutils.MAX_LEVEL_CAP
    if not 0 < max_level_int <= max_level_cap:
        return False
    character.max_level = max_level_int
    charactersprovider.add_or_update_player(player)
    return True


def set_character_leveling_rate(player_id, character_name: str, leveling_rate) -> bool:
    player = charactersprovider.get_player(player_id)
    character = find_character_or_throw(player, character_name)
    character.leveling_rate = float(leveling_rate)
    charactersprovider.add_or_update_player(player)
    return True


def add_arbitrary_tokens(player_id, quantity:int, token_rarity: TokenRarity) -> bool:
    if quantity <= 0:
        return False
    player = charactersprovider.get_player(player_id)
    _add_tokens_to_player(player, quantity, token_rarity)
    charactersprovider.add_or_update_player(player)
    return True


def subtract_arbitrary_tokens(player_id, quantity:int, token_rarity: TokenRarity) -> bool:
    if quantity <= 0:
        return False
    player = charactersprovider.get_player(player_id)
    _add_tokens_to_player(player, -quantity, token_rarity)
    charactersprovider.add_or_update_player(player)
    return True


def _add_tokens_to_player(player: Player, quantity:int, token_rarity: TokenRarity):
    if token_rarity == TokenRarity.Common:
        player.common_tokens += quantity
    elif token_rarity == TokenRarity.Uncommon:
        player.uncommon_tokens += quantity
    elif token_rarity == TokenRarity.Rare:
        player.rare_tokens += quantity
    elif token_rarity == TokenRarity.VeryRare:
        player.very_rare_tokens += quantity
    elif token_rarity == TokenRarity.Legendary:
        player.legendary_tokens += quantity
