CHARACTER_STATUS_ACTIVE = "active"
CHARACTER_STATUS_INACTIVE = "inactive"
CHARACTER_STATUS_DEAD = "dead"
VALID_CHARACTER_STATUSES = [CHARACTER_STATUS_ACTIVE, CHARACTER_STATUS_INACTIVE, CHARACTER_STATUS_DEAD]


PARAMETER_NAME = "name"
PARAMETER_CHARACTER = "character"
PARAMETER_CLASS = "class"
PARAMETER_LEVEL = "level"


MAX_LEVEL_CAP = 20
MAX_CLASS_NAME_LENGTH = 20


BASE_CLASS_LEVEL_SWAP_COST = 3
CLASS_LEVEL_SWAP_COST_INCREMENT = 2


def class_level_swap_cost(previous_class_swaps: int, number_of_intended_swaps: int) -> int:
    if previous_class_swaps < 0 or number_of_intended_swaps <= 0:
        raise ValueError('Invalid class level swap counts.')
    swaps = number_of_intended_swaps
    return swaps * BASE_CLASS_LEVEL_SWAP_COST \
        + CLASS_LEVEL_SWAP_COST_INCREMENT * swaps * previous_class_swaps \
        + CLASS_LEVEL_SWAP_COST_INCREMENT * swaps * (swaps - 1) // 2


def character_status_to_visibility(status: str) -> bool:
    return status == CHARACTER_STATUS_ACTIVE


def is_character_status_valid(status: str) -> bool:
    return status in VALID_CHARACTER_STATUSES


def status_label(status: str) -> str:
    if not is_character_status_valid(status):
        raise Exception(f'Invalid status: {status}')
    if status == CHARACTER_STATUS_ACTIVE:
        return 'Active'
    elif status == CHARACTER_STATUS_INACTIVE:
        return 'Inactive'
    elif status == CHARACTER_STATUS_DEAD:
        return 'Dead'
    else:
        raise Exception(f'Invalid status: {status}')


def status_description(status: str) -> str:
    if not is_character_status_valid(status):
        raise Exception(f'Invalid status: {status}')
    if status == CHARACTER_STATUS_ACTIVE:
        return 'The character is being actively played.'
    elif status == CHARACTER_STATUS_INACTIVE:
        return 'The character is not or cannot be played.'
    elif status == CHARACTER_STATUS_DEAD:
        return 'The character is dead.'
    else:
        raise Exception(f'Invalid status: {status}')


def status_emoji(status: str) -> str:
    if not is_character_status_valid(status):
        raise Exception(f'Invalid status: {status}')
    if status == CHARACTER_STATUS_ACTIVE:
        return '\U00002705'
    elif status == CHARACTER_STATUS_INACTIVE:
        return '\U000023F8'
    elif status == CHARACTER_STATUS_DEAD:
        return '\U0001F480'
    else:
        raise Exception(f'Invalid status: {status}')
