class ClassLevelSwapCost:
    def __init__(self, cost: int, previous_swaps: int, number_of_swaps: int,
                 available_common_tokens: int, has_enough_tokens: bool, can_swap_levels: bool):
        self.cost: int = cost
        self.previous_swaps: int = previous_swaps
        self.number_of_swaps: int = number_of_swaps
        self.available_common_tokens: int = available_common_tokens
        self.has_enough_tokens: bool = has_enough_tokens
        self.can_swap_levels: bool = can_swap_levels
