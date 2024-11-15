from model.addsessiondata import AddSessionData
from model.player import Player
from model.character import Character
from model.characterclass import CharacterClass
from provider import charactersprovider
from util.utils import *
from util import utils


def add_session(player_id_to_data: dict[str, AddSessionData]) -> bool:
    player_ids = list(player_id_to_data.keys())
    players: list[Player] = charactersprovider.get_players(player_ids)
    if len(players) != len(player_ids):
        raise Exception("Invalid player data provided.")
    dungeon_master = None
    # Find dungeon master
    for potential_dm in players:
        if player_id_to_data[potential_dm.player_id].is_dm:
            dungeon_master = potential_dm
            break
    for player in players:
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
                # level up if needed
                if character.character_level < 20:
                    sessions_needed_for_next_level = utils.sessions_to_next_level(character.character_level)
                    character.sessions_on_this_level += 1
                    should_level_up = character.sessions_on_this_level >= sessions_needed_for_next_level
                    leveled_up = False
                    if should_level_up:
                        character.character_level += 1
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
