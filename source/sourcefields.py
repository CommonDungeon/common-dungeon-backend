
# Item fields
ITEM_FIELD_ID = "id"
ITEM_FIELD_RARITY = "rarity"
ITEM_FIELD_NAME = "name"
ITEM_FIELD_PRICE = "price"
ITEM_FIELD_ATTUNEMENT = "attunement"
ITEM_FIELD_RARITY_LEVEL = "rarity_level"
ITEM_FIELD_DESCRIPTION = "description"
ITEM_FIELD_OFFICIAL = "official"
ITEM_FIELD_BANNED = "banned"
ITEM_FIELD_CONSUMABLE = "consumable"
ITEM_FIELD_ALWAYS_AVAILABLE = "always_available"
ITEM_FIELD_VARIANTS = "variants"
# Only in the item table: clients don't get these.
ITEM_FIELD_IN_CATALOG = "in_catalog"
ITEM_FIELD_ORIGIN = "origin"

# In inventories, reserved items and the magic shop: the id of the item's row in the item table.
ITEM_REFERENCE_FIELD_ITEM_ID = "item_id"

INVENTORY_ITEM_FIELD_QUANTITY = "quantity"
INVENTORY_ITEM_FIELD_INDEX = "index"
INVENTORY_ITEM_FIELD_SELLABLE = "sellable"
INVENTORY_ITEM_FIELD_VARIANT = "variant"
INVENTORY_ITEM_FIELD_CURRENT_HOLDER = "current_holder"

SHOP_ITEM_FIELD_SOLD = "sold"

# Player fields
PLAYER_FIELD_NAME = "name"
PLAYER_FIELD_PLAYER_ROLE = "player_role"
PLAYER_FIELD_PLAYER_STATUS = "player_status"
PLAYER_FIELD_PLAYER_LEVEL = "player_level"
PLAYER_FIELD_SESSIONS_ON_THIS_LEVEL = "sessions_on_this_level"
PLAYER_FIELD_COMMON_TOKENS = "common_tokens"
PLAYER_FIELD_UNCOMMON_TOKENS = "uncommon_tokens"
PLAYER_FIELD_RARE_TOKENS = "rare_tokens"
PLAYER_FIELD_VERY_RARE_TOKENS = "very_rare_tokens"
PLAYER_FIELD_LEGENDARY_TOKENS = "legendary_tokens"
PLAYER_FIELD_LAST_BUNDLE_RARITY = "last_bundle_rarity"
PLAYER_FIELD_CHARACTERS = "characters"
PLAYER_FIELD_INVENTORY = "inventory"
PLAYER_FIELD_RESERVED_ITEMS = "reserved_items"
PLAYER_FIELD_INVENTORY_MESSAGES = "inventory_messages"
PLAYER_FIELD_RESERVED_ITEMS_MESSAGES = "reserved_items_messages"
PLAYER_FIELD_LAST_PLAYED = "last_played"

CHARACTER_FIELD_NAME = "character_name"
CHARACTER_FIELD_LEVEL = "character_level"
CHARACTER_FIELD_MAX_LEVEL = "max_level"
CHARACTER_FIELD_CLASSES = "classes"
CHARACTER_FIELD_LAST_DM = "last_dm"
CHARACTER_FIELD_SESSIONS = "sessions_on_this_level"
CHARACTER_FIELD_STATUS = "status"
CHARACTER_FIELD_SESSIONS_TO_NEXT_LEVEL = "sessions_to_next_level"
CHARACTER_FIELD_LEVELING_RATE = "leveling_rate"
DEFAULT_LEVELING_RATE = 1.0
CHARACTER_FIELD_LEVEL_SWAPS = "level_swaps"
DEFAULT_LEVEL_SWAPS = 0

CLASS_FIELD_NAME = "class_name"
CLASS_FIELD_LEVEL = "level"
CLASS_FIELD_IS_PRIMARY = "is_primary"

POST_FIELD_GROUP_NAME = "group_name"
POST_FIELD_LAST_EDITOR = "last_editor"

# Element Tree node fields
NODE_FIELD_ID = "id"
NODE_FIELD_PARENT_ID = "parent_id"
NODE_FIELD_TYPE = "node_type"
NODE_FIELD_NAME = "name"
NODE_FIELD_SORT_ORDER = "sort_order"
NODE_FIELD_CREATED_AT = "created_at"
NODE_FIELD_UPDATED_AT = "updated_at"
NODE_FIELD_CREATED_BY = "created_by_player_id"
NODE_FIELD_LAST_MODIFIED_BY = "last_modified_by_player_id"
NODE_FIELD_CHILDREN = "children"

RULE_FIELD_BODY = "body"
