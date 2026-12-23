# Common D&D Backend API Documentation

This document describes all available API endpoints, what they do, request formats, and expected responses.

## Overview

- **Base URL**: `http://localhost:8080` (local) or your deployed server
- **Authentication**: Discord OAuth2 tokens via `Authorization: Bearer <token>` header
- **Content-Type**: `application/json` for POST requests

---

## Authentication Levels

| Level | Description |
|-------|-------------|
| **Admin** | Full system access |
| **Moderator** | Admin operations + moderation features |
| **Regular** | Standard user operations with own data |
| **Public** | No authentication required |

---

## Common Error Responses

| Status Code | Meaning |
|-------------|---------|
| 400 | Bad request (invalid parameters) |
| 401 | Unauthorized (invalid/missing token) |
| 404 | Not found |
| 413 | Request body too large: over 2 MB on any route, or over a route's own lower limit |
| 417 | Missing or invalid required data |
| 418 | Operation failed |
| 422 | Unprocessable entity |
| 498 | Token expired |
| 500 | Server error |
| 503 | Down for maintenance (see [Maintenance Mode](#maintenance-mode)) |

All error responses follow this format:
```json
{
  "message": "Error description"
}
```

### Maintenance Mode

While the server is in maintenance mode, every request gets a 503, whatever its token:
```json
{
  "message": "Down for maintenance"
}
```

Only these endpoints still answer:
- `GET /`
- `GET /download_all_data`
- `GET /download_sqlite_backup`

New WebSocket connections are refused too. A client that keeps retrying, as Socket.IO clients do after losing a
connection, gets through once maintenance is over.

---

## Endpoints

### Authentication & User Management

#### `GET /login`
Initiates Discord OAuth2 login flow.

- **Auth Required**: No
- **Request**: No body required
- **Response**: Redirects to Discord authorization

---

#### `GET /auth/discord/callback`
Discord OAuth2 callback endpoint (called automatically by Discord).

- **Auth Required**: No
- **Response**: Creates session and stores auth token

---

#### `POST /auth/code`
Android OAuth flow for mobile authentication.

- **Auth Required**: No
- **Request Body**:
```json
{
  "code": "authorization_code",
  "code_verifier": "pkce_verifier",
  "redirect_uri": "redirect_uri"
}
```
- **Success Response** (200):
```json
{
  "access_token": "token_string"
}
```
- **Error Responses**:
  - 400: Failed to exchange code or invalid scope
  - 500: OAuth flow failed

---

#### `GET /api/user`
Get current authenticated user information.

- **Auth Required**: Yes (any valid token)
- **Success Response** (200):
```json
{
  "auth_token": "token",
  "id": "player_id",
  "username": "discord_username",
  "global_name": "display_name",
  "avatar": "avatar_url"
}
```
- **Error Responses**:
  - 401: No token
  - 412: User not a registered player
  - 498: Token expired

---

#### `GET /logout`
Log out and remove session.

- **Auth Required**: Optional
- **Success Response** (200):
```json
{
  "message": "Log out successful!"
}
```

---

#### `GET /is_admin`
Check if current user is an admin.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "is_admin": true
}
```

---

#### `GET /is_at_least_moderator`
Check if current user is moderator or higher.

- **Auth Required**: Moderator
- **Success Response** (200):
```json
{
  "is_at_least_moderator": true
}
```

---

### Player Management

#### `GET /get_player`
Get a specific player's data.

- **Auth Required**: Regular
- **Query Parameters**:
  - `player_id` (required): Player ID
  - `include_inventory` (optional): `"true"` or `"false"` (default: `"false"`)
  - `include_characters` (optional): `"true"` or `"false"` (default: `"false"`)
- **Success Response** (200): Player object with optional inventory/characters. The entries of `inventory` and
  `reserved_items` are item objects as in `GET /get_all_items`, with these differences:
  - `item_id` instead of `id`. A copy that is still stored in the old format has none.
  - `rarity` and `rarity_level` are the ones the copy was bought or reserved at. They set the price and the refund.
  - Inventory entries also have `quantity`, `index` and `sellable`, and `variant` and `current_holder` when set.
- **Error Response**: 417 - Player not found

---

#### `GET /get_players`
Get multiple players' data.

- **Auth Required**: Regular
- **Query Parameters**:
  - `player_ids` (required): List of player IDs
  - `include_inventory` (optional): `"true"` or `"false"` (default: `"true"`)
  - `include_characters` (optional): `"true"` or `"false"` (default: `"true"`)
- **Success Response** (200): Array of player objects
- **Error Response**: 417 - Player IDs not provided

---

#### `GET /get_all_players`
Get all players.

- **Auth Required**: Regular
- **Query Parameters**:
  - `include_inventory` (optional): `"true"` or `"false"` (default: `"false"`)
  - `include_characters` (optional): `"true"` or `"false"` (default: `"false"`)
- **Success Response** (200): Array of all player objects

---

#### `GET /get_active_players`
Get all active players (status = Active).

- **Auth Required**: Regular
- **Query Parameters**:
  - `include_inventory` (optional): `"true"` or `"false"` (default: `"false"`)
  - `include_characters` (optional): `"true"` or `"false"` (default: `"false"`)
- **Success Response** (200): Array of active player objects

---

#### `GET /get_inactive_players`
Get all players whose `last_played` timestamp is older than 6 months (180 days). Players with `last_played == 0` (never played / pre-backfill) are included.

- **Auth Required**: Admin
- **Query Parameters**: None
- **Success Response** (200): Object mapping `player_id` to player data (no inventory, no characters), e.g.:
```json
{
  "<player_id>": {
    "name": "...",
    "player_role": "Regular",
    "player_status": "Active",
    "player_level": 5,
    "last_played": 0
  }
}
```

---

#### `POST /get_players_play_history`
For each given player, return the session timestamps they played within a recent time window — both with any DM and (optionally) with a specific DM. The window runs from now backwards by `period_millis`; results are newest-first. Timestamps are Unix seconds (as stored in the session logs).

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_ids": ["<player_id>", "..."],
  "dm_player_id": "<player_id>",
  "period_millis": 2592000000
}
```
  - `player_ids` (required, array): Players to report on.
  - `dm_player_id` (optional, string): When provided, also collect the timestamps of sessions this DM ran.
  - `period_millis` (required, int): Lookback window in milliseconds, measured from now.
- **Success Response** (200): Object mapping each `player_id` to two timestamp lists (newest-first). `played_with_dm` is `[]` when `dm_player_id` is omitted.
```json
{
  "<player_id>": {
    "played_with_any_dm": [1717000000, 1716000000],
    "played_with_dm": [1717000000]
  }
}
```
- **Error Responses**:
  - 400: `period_millis` is not an integer
  - 417: `player_ids` or `period_millis` not provided

---

#### `GET /get_own_player_data`
Get current authenticated player's own data.

- **Auth Required**: Yes (Discord token)
- **Query Parameters**:
  - `include_inventory` (optional): `"true"` or `"false"` (default: `"false"`)
  - `include_characters` (optional): `"true"` or `"false"` (default: `"false"`)
- **Success Response** (200): Player object with `player_id`
- **Error Response**: 401 - Invalid token or session not found

---

#### `GET /get_own_characters`
Get current authenticated player's characters.

- **Auth Required**: Regular
- **Success Response** (200): Array of character objects for the caller

---

#### `POST /add_player`
Add a new player.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "player_name": "name",
  "character_name": "character",
  "class_name": "class",
  "leveling_rate": 2.0
}
```
  - `leveling_rate` (optional, float): Multiplier applied to the per-level sessions formula for the created starter character. Defaults to `2.0` when omitted.
- **Success Response** (200):
```json
{
  "message": "Player added.",
  "log_data": {...}
}
```
- **Error Response**: 418 - Player not added

---

#### `POST /delete_player`
Delete a player.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Player 'id' deleted successfully."
}
```
- **Error Response**: 417 - Player ID not provided

---

#### `POST /update_in_players`
Bulk update multiple players.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "players_data": {...}
}
```
  - `players_data`: Player objects by player ID, as `GET /get_player` returns them. In `inventory` and `reserved_items`
    only the reference to the item is stored: an entry without `item_id` is matched to an item by name, ignoring
    capitalization, and if none has that name, a new item is added outside the catalog.
- **Success Response** (200):
```json
{
  "message": "Players updated successfully."
}
```
- **Error Response**: 417 - Players data not provided

---

#### `POST /change_player_role`
Change a player's role.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "player_role": "Regular|Moderator|Admin"
}
```
- **Success Response** (200):
```json
{
  "message": "Player role was changed."
}
```
- **Error Response**: 418 - Role change failed

---

#### `POST /change_player_status`
Change player status.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "player_status": "Active|Inactive|Banned"
}
```
- **Success Response** (200):
```json
{
  "message": "Player status was changed."
}
```
- **Error Response**: 418 - Status change failed

---

### Character Management

#### `POST /add_player_session`
Add players to current game session.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "players_data": [
    {
      "player_id": "id",
      "character_name": "name",
      "class_name": "class",
      "is_dm": false
    }
  ]
}
```
- **Success Response** (200):
```json
{
  "message": "Session added.",
  "log_data": {...}
}
```
- **WebSocket Event**: Emits `refresh_player_messages`
- **Error Response**: 418 - Could not add session

---

#### `POST /remove_player_session`
Remove players from session.

- **Auth Required**: Admin
- **Request Body**: Same structure as `add_player_session`
- **Success Response** (200): Session removed with log data
- **WebSocket Event**: Emits `refresh_player_messages`
- **Error Response**: 418 - Could not remove session

---

#### `POST /add_character`
Add a new character to a player.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "character_name": "name",
  "character_level": 1,
  "classes_data": [
    {
      "class_name": "Wizard",
      "class_level": 3
    }
  ],
  "leveling_rate": 1.0
}
```
  - `leveling_rate` (optional, float): Multiplier applied to the per-level sessions formula for this character. Defaults to `1.0` when omitted.
- **Success Response** (200):
```json
{
  "message": "Character added.",
  "log_data": {...}
}
```
- **Error Response**: 418 - Character not added

---

#### `POST /delete_character`
Delete a character.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "character_name": "name"
}
```
- **Success Response** (200):
```json
{
  "message": "Character deleted."
}
```
- **Error Response**: 418 - Character not deleted

---

#### `POST /change_character_name`
Rename a character.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "old_character_name": "old_name",
  "new_character_name": "new_name"
}
```
- **Success Response** (200):
```json
{
  "message": "Character name changed."
}
```
- **Error Response**: 418 - Name change failed

---

#### `POST /swap_character_class_levels`
Swap class levels between two classes.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "character_name": "name",
  "class_to_remove_from": "class1",
  "class_to_add_to": "class2"
}
```
- **Success Response** (200):
```json
{
  "message": "Character class levels swapped."
}
```
- **Error Response**: 418 - Swap failed

---

#### `GET /calculate_class_level_swap_cost`
Project the common token cost of moving class levels on one of the caller's own characters, without changing anything. The price escalates permanently per character: the first level ever swapped costs 3 common tokens, the next 5, the next 7, and so on (`+2` each). A batch of `number_of_swaps` levels is charged as the sum of the next `number_of_swaps` individual prices, so 2 levels on a character that has never swapped cost `3 + 5 = 8`. The running counter is the character's `level_swaps` field and it never resets.

- **Auth Required**: Regular (uses player_id from token, so it cannot be called with the bot secret)
- **Query Parameters**:
  - `character_name` (required, string): Name of one of the caller's own characters.
  - `class_to_remove_from` (required, string): Class that gives up the levels.
  - `class_to_add_to` (required, string): Class that receives the levels. Created if the character does not have it yet. Trimmed of surrounding whitespace, then must be 1-20 characters.
  - `number_of_swaps` (required, int): How many levels to move. Must be between 1 and 20.
- **Example**: `?character_name=Jade&class_to_remove_from=Bard&class_to_add_to=Warlock&number_of_swaps=2`
- **Success Response** (200): Returned whenever the arguments are valid. `has_enough_tokens` and `can_swap_levels` carry the verdict — both must be true for `POST /swap_own_character_class_levels` to succeed.
```json
{
  "cost": 8,
  "previous_swaps": 0,
  "number_of_swaps": 2,
  "available_common_tokens": 5,
  "has_enough_tokens": false,
  "can_swap_levels": true
}
```
- **Error Responses**:
  - 417: Missing or non-numeric arguments, `number_of_swaps` outside 1-20, `class_to_add_to` blank or longer than 20 characters, or no player session for the token
  - 422: Player or character not found

---

#### `POST /swap_own_character_class_levels`
Move class levels on one of the caller's own characters, paying the common token cost quoted by `GET /calculate_class_level_swap_cost`. All or nothing: if the character cannot give up that many levels, or the player cannot afford the whole batch, nothing is changed and no tokens are spent. On success the cost is deducted from the player's common tokens, the character's `level_swaps` counter grows by `number_of_swaps`, and the transaction is logged.

- **Auth Required**: Regular (uses player_id from token)
- **Request Body**:
```json
{
  "character_name": "name",
  "class_to_remove_from": "class1",
  "class_to_add_to": "class2",
  "number_of_swaps": 2
}
```
  - `class_to_add_to` (required, string): Trimmed of surrounding whitespace, then must be 1-20 characters.
  - `number_of_swaps` (required, int): Must be between 1 and 20.
- **Success Response** (200):
```json
{
  "message": "Swapped 2 level(s) from class1 to class2.",
  "cost": 8,
  "total_level_swaps": 2,
  "remaining_common_tokens": 4
}
```
- **Error Responses**:
  - 400: Invalid or missing JSON body
  - 417: Missing arguments, `number_of_swaps` outside 1-20, `class_to_add_to` blank or longer than 20 characters, or not enough common tokens
  - 418: The character cannot give up that many levels of `class_to_remove_from`
  - 422: Player or character not found

---

#### `POST /set_character_max_level`
Set max level for a character.

- **Auth Required**: Regular (uses player_id from token)
- **Request Body**:
```json
{
  "character_name": "name",
  "max_level": 20
}
```
- **Success Response** (200):
```json
{
  "message": "Successfully set the max level..."
}
```
- **Error Response**: 417 - Missing data or operation failed

---

#### `POST /set_character_leveling_rate`
Set the per-character `leveling_rate` multiplier used by the sessions-to-next-level formula.

- **Auth Required**: Regular (uses player_id from token)
- **Request Body**:
```json
{
  "character_name": "name",
  "leveling_rate": 1.5
}
```
  - `leveling_rate` (required, float): Stored as-is. The compute layer silently clamps it to `1` if `<= 0` and the resulting sessions-per-level is `max(1, round(default * leveling_rate))`.
- **Success Response** (200):
```json
{
  "message": "Successfully set the leveling rate of name to 1.5."
}
```
- **Error Response**: 417 - Missing data or operation failed

---

#### `POST /update_character_status`
Update character status.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "character_name": "name",
  "new_status": "status_value"
}
```
- **Success Response** (200):
```json
{
  "message": "Character status change was successful"
}
```
- **Error Responses**:
  - 400: Invalid JSON or missing fields
  - 401: Player ID extraction failed
  - 422: Status change failed

---

#### `GET /sessions_to_next_level`
Calculate sessions required to advance from the given current levels to the next level, applying a `leveling_rate` multiplier. Duplicate levels are deduplicated silently. The same `leveling_rate` is applied to every level in the request.

- **Auth Required**: Regular
- **Query Parameters**:
  - `current_levels` (required, list of int, repeated key): Current character levels, e.g. `?current_levels=1&current_levels=3&current_levels=5`
  - `leveling_rate` (required, float): Multiplier applied to the default sessions-per-level values. Silently clamped to `1` if `<= 0`. Final result is `max(1, round(default * leveling_rate))`. Pass a character's stored `leveling_rate` for per-character queries; pass `1.0` for bulk lookups that aren't tied to a character.
- **Example**: `?current_levels=1&current_levels=3&current_levels=5&leveling_rate=2`
- **Success Response** (200):
```json
{
  "sessions_to_next_level": {
    "1": 2,
    "3": 4,
    "5": 6
  }
}
```
- **Error Response**: 417 - Invalid or missing arguments

---

### Inventory & Items

#### `POST /add_to_inventory`
Add item to player inventory (manual admin operation). If an item has this name, ignoring capitalization, the entry
refers to it. Otherwise a new item is added outside the catalog. Either way the entry keeps the given rarity.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "player_id": "id",
  "item_name": "name",
  "item_rarity": "rarity",
  "item_rarity_level": "level",
  "sellable": false
}
```
- **Success Response** (200):
```json
{
  "message": "Successfully added item_name to player id inventory",
  "log_data": {...}
}
```
- **Error Response**: 417 - Missing required fields or operation failed

---

#### `POST /sell_item_from_inventory`
Sell/refund item from player inventory. The refund depends on the rarity the item was bought at.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "item_index": 0
}
```
- **Success Response** (200):
```json
{
  "message": "Item sold."
}
```
- **Error Response**: 418 - Could not sell item

---

#### `POST /delete_item_from_inventory`
Delete item from inventory (no refund).

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "item_index": 0
}
```
- **Success Response** (200):
```json
{
  "message": "Item deleted."
}
```
- **Error Response**: 418 - Could not delete item

---

#### `POST /set_item_current_holder`
Set the current holder name for an item in the caller's inventory.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "item_index": 0,
  "holder_name": "name"
}
```
- **Success Response** (200):
```json
{
  "message": "Item holder updated."
}
```
- **Error Responses**:
  - 422: Invalid holder name length (must not exceed 1000 characters)
  - 418: Update failed

---

#### `POST /sell_item_by_rarity`
Sell item by rarity (moderator operation).

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "player_id": "id",
  "rarity": "Common|Uncommon|Rare|VeryRare|Legendary",
  "rarity_level": "level"
}
```
- **Success Response** (200):
```json
{
  "message": "Item sold."
}
```
- **Error Response**: 418 - Could not sell item

---

#### `GET /get_all_items`
Get the items of the catalog, sorted by name. Without parameters it returns all of them, banned ones included.

- **Auth Required**: Regular
- **Query Parameters** (all optional; an item has to match every one that is sent):
  - `banned`: `true` or `false`
  - `always_available`: `true` or `false`
  - `attunement`: `true` or `false`
  - `consumable`: `true` or `false`
  - `official`: `true` or `false`
  - `rarity`: One or more of `common`, `uncommon`, `rare`, `very rare`, `legendary` and `artifact`, separated by commas
  - `rarity_level`: `minor`, `major` or both, separated by a comma
- **Example**: `/get_all_items?banned=false&rarity=rare,very rare`
- **Success Response** (200): Array of item objects
```json
[
  {
    "id": 12,
    "name": "+1 Armor",
    "description": "You have a +1 bonus to AC while wearing this armor.",
    "price": "1500 gp",
    "rarity": "rare",
    "rarity_level": "major",
    "attunement": false,
    "consumable": false,
    "official": true,
    "banned": false,
    "always_available": true,
    "variants": ["Breastplate Armor +1", "Chain Mail Armor +1"]
  }
]
```
  Only items that have variants have the `variants` field. A banned item can have another rarity, such as `varies`, and an
  empty `rarity_level`.
- **Error Response**: 400 - Unknown parameter, or a value that isn't one of the above

---

#### `GET /get_all_static_shop_items`
Get all static shop items, without their token prices. See [Shops](#shops) for which items those are.

- **Auth Required**: Regular
- **Success Response** (200): Array of item objects, as in `GET /get_all_items`

---

### Shops

Which shop sells an item depends on its `always_available` and `banned` fields:

| Item | Static shop | Magic shop |
|------|-------------|------------|
| `always_available`, not banned | always sold | never |
| not `always_available`, not banned | never | can be drawn |
| `banned` | never | never |

- Every common item that isn't banned is `always_available`, so the magic shop never holds a common.
- `rarity` and `rarity_level` set the token price. They don't decide which shop sells the item.
- A new magic shop has 20 items: one of each character's tier (levels 1-4 uncommon, 5-9 rare, 10-14 very rare, 15-20
  legendary), then random ones from uncommon up to the highest of those tiers.

---

#### `GET /static_shop_items`
Get static shop items with token prices.

- **Auth Required**: Regular
- **Success Response** (200): Array of items with `price_in_tokens` calculated

---

#### `POST /buy_static_shop_item`
Buy item from static shop.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "item_name": "name",
  "variant": "variant_id"
}
```
- **Success Response** (200):
```json
{
  "message": "item_name bought successfully."
}
```
- **Error Responses**:
  - 404: The static shop doesn't sell an item with this name
  - 417: Item could not be sold

---

#### `GET /get_magic_shop_items`
Get current magic shop items.

- **Auth Required**: Regular
- **Success Response** (200): Array of item objects as in `GET /get_all_items`, or `[]` if no shop was ever generated.
  They have `item_id` instead of `id`, and also `index`, `quantity` (`-1` is unlimited), `sold`, `sellable` and
  `price_in_tokens`. `rarity` and `rarity_level` are the ones the shop was generated with. `price_in_tokens` is
  calculated from them, and is `null` if they have no token price.

---

#### `POST /generate_magic_shop`
Generate a new magic shop based on character levels.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "character_levels_csv": "5,7,7,9"
}
```
- **Success Response** (200):
```json
{
  "magic_shop_string": "generated_shop_string"
}
```
- **Error Response**: 417 - `character_levels_csv` not provided

---

#### `POST /buy_magic_shop_item_by_index`
Buy magic shop item at the given index for the caller.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "item_index": 1,
  "item_name": "name",
  "variant": "variant_id"
}
```
  - `item_index` (required, int): The item's `index` in `GET /get_magic_shop_items`.
  - `item_name` (optional, string): The name of the item the player saw at `item_index`. If another item is there now,
    because the shop was regenerated, nothing is sold.
  - `variant` (optional, string): Stored on the item in the player's inventory. Without it, the item is sold without a
    variant, even if it has `variants`.
- **Success Response** (200):
```json
{
  "sold_item_name": "name"
}
```
- **Error Responses**:
  - 409: The item at `item_index` isn't `item_name`
  - 417: Item could not be sold

---

#### `GET /get_magic_shop_last_date`
Get when magic shop was last updated.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "magic_shop_last_date": "timestamp_or_-1"
}
```

---

#### `POST /set_in_magic_shop`
Update magic shop items.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "items": [...]
}
```
  - `items`: Entries with `index`, `quantity`, `sold`, `sellable`, and either `item_id` or a whole item object. A whole
    item is matched by name, as in `POST /update_in_players`. `rarity` and `rarity_level` set the price; with `item_id`
    they can be left out, and the item's own count.
- **Success Response** (200):
```json
{
  "message": "Magic shop items updated."
}
```
- **Error Response**: 417 - Items not provided

---

### Tokens (Currency)

#### `POST /add_arbitrary_tokens`
Add tokens to player (moderator operation).

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "player_id": "id",
  "quantity": 100,
  "token_rarity": "Common|Uncommon|Rare|VeryRare|Legendary"
}
```
- **Success Response** (200):
```json
{
  "message": "Successfully added quantity rarity tokens to player id"
}
```
- **Error Response**: 417 - Invalid rarity, quantity, or player ID

---

#### `POST /subtract_arbitrary_tokens`
Subtract tokens from player.

- **Auth Required**: Moderator
- **Request Body**: Same as `add_arbitrary_tokens`
- **Success Response** (200):
```json
{
  "message": "Successfully subtracted quantity rarity tokens from player id"
}
```
- **Error Response**: 417 - Invalid parameters

---

#### `GET /calculate_token_conversion`
Calculate token conversion rates.

- **Auth Required**: Regular
- **Query Parameters**:
  - `from_rarity`: Source rarity
  - `to_rarity`: Target rarity
  - `value`: Amount to convert
- **Success Response** (200):
```json
{
  "subtracted": 100,
  "added": 50
}
```
- **Error Response**: 417 - Invalid arguments

---

#### `POST /do_token_conversion`
Perform token conversion for player.

- **Auth Required**: Regular
- **Request Body**:
```json
{
  "from_rarity": "Common",
  "to_rarity": "Uncommon",
  "value": 100
}
```
- **Success Response** (200):
```json
{
  "message": "Tokens converted successfully."
}
```
- **Error Response**: 417 - Not enough tokens or invalid arguments

---

#### `POST /add_missing_bundles`
Add missing token bundles to player.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Missing token bundles added successfully."
}
```
- **Error Response**: 417 - Player ID not provided

---

### Logging

#### `GET /get_all_session_logs`
Get all session logs.

- **Auth Required**: Regular
- **Success Response** (200): Array of session log objects

---

#### `GET /get_session_logs_range`
Get session logs within timestamp range.

- **Auth Required**: Regular
- **Query Parameters**:
  - `start` (required): Start timestamp (unix)
  - `end` (required): End timestamp (unix)
- **Success Response** (200): Array of logs in range
- **Error Responses**:
  - 400: Invalid timestamps
  - 417: Missing required parameters

---

### Rules

The rules document is a tree of rules: each rule has a name, its own text in `body`, and any number of child rules. A rule object has `id` (never reused after a delete), `parent_id` (`null` for a top-level rule), `node_type` (always `"Rule"`), `name`, `body` (`""` when the rule has no text of its own), `sort_order` (its position among its siblings, lowest first), `created_at` and `updated_at` (epoch milliseconds, UTC), and `created_by_player_id` and `last_modified_by_player_id` (the editor's Discord player ID, or `null` for a bot call that names no `player_id`). A rule's `name` is at most 100 characters once trimmed, and its `body` at most 3000, counted as Unicode code points: an emoji counts once, where JavaScript's `.length` counts it twice. `GET /get_rules_outline` and `GET /get_rules` return the top-level rules in order, each with a `children` array of rule objects nested the same way. Every `POST` route below answers 417 when the request body is not a JSON object, and 413 when the request body is larger than 64 KB.

#### `GET /get_rules_outline`
Get the whole rules tree without rule bodies, e.g. for a table of contents.

- **Auth Required**: Regular
- **Success Response** (200):
```json
[
  {
    "id": 1,
    "parent_id": null,
    "node_type": "Rule",
    "name": "Combat",
    "sort_order": 0,
    "created_at": 1790918089621,
    "updated_at": 1790918089621,
    "created_by_player_id": "123456789012345678",
    "last_modified_by_player_id": "123456789012345678",
    "children": [...]
  }
]
```

---

#### `GET /get_rules`
Get the whole rules tree with every rule's `body`.

- **Auth Required**: Regular
- **Success Response** (200): Same shape as `GET /get_rules_outline`, with `body` on every rule

---

#### `GET /get_rule`
Get one rule with its `body`, plus breadcrumbs showing where it sits in the tree.

- **Auth Required**: Regular
- **Query Parameters**:
  - `rule_id` (required): Rule ID
- **Success Response** (200):
```json
{
  "id": 4,
  "parent_id": 2,
  "node_type": "Rule",
  "name": "Ties",
  "body": "The creature with the higher Dexterity acts first.",
  "sort_order": 0,
  "created_at": 1790918089621,
  "updated_at": 1790918089621,
  "created_by_player_id": "123456789012345678",
  "last_modified_by_player_id": "123456789012345678",
  "breadcrumbs": [
    {"id": 1, "parent_id": null, "name": "Combat", ...},
    {"id": 2, "parent_id": 1, "name": "Initiative", ...},
    {"id": 4, "parent_id": 2, "name": "Ties", ...}
  ]
}
```
  - `breadcrumbs`: The rules from the top level down to and including this one, without `body`
- **Error Responses**:
  - 404: No rule with that ID
  - 417: `rule_id` missing or not a rule ID

---

#### `POST /add_rule`
Add a rule at the end of its parent's children, or at the end of the top level.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "name": "Initiative",
  "parent_id": 1,
  "body": "Roll a d20 and add your Dexterity modifier."
}
```
  - `name` (required, string): Trimmed of surrounding whitespace, then must not be blank.
  - `parent_id` (optional, int): The parent rule's ID. Omit it or send `null` for a top-level rule.
  - `body` (optional, string): Defaults to `""`.
- **Success Response** (200): The new rule object, with `body`
- **WebSocket Event**: Emits `refresh_rules` with the new rule's ID
- **Error Responses**:
  - 417: `name` not a string, `parent_id` neither a rule ID nor `null`, or `body` not a string
  - 422: `name` is blank or longer than 100 characters, `body` is longer than 3000 characters, or the parent rule doesn't exist

---

#### `POST /change_rule_name`
Rename a rule. Its `body` is left alone.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "rule_id": 2,
  "name": "Initiative order"
}
```
  - `name` (required, string): Trimmed of surrounding whitespace, then must not be blank.
- **Success Response** (200): The renamed rule object, with `body`
- **WebSocket Event**: Emits `refresh_rules` with the rule's ID
- **Error Responses**:
  - 404: No rule with that ID
  - 417: `rule_id` missing or not a rule ID, or `name` not a string
  - 422: `name` is blank or longer than 100 characters

---

#### `POST /update_rule_body`
Replace a rule's `body`.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "rule_id": 2,
  "body": "Roll a d20 and add your Dexterity modifier."
}
```
  - `body` (required, string): The new text. Send `""` to clear it.
- **Success Response** (200): The updated rule object, with `body`
- **WebSocket Event**: Emits `refresh_rules` with the rule's ID
- **Error Responses**:
  - 404: No rule with that ID
  - 417: `rule_id` missing or not a rule ID, or `body` not a string
  - 422: `body` is longer than 3000 characters, or the node with that ID is not a rule

---

#### `POST /move_rule`
Move a rule, together with everything under it, to the end of another rule's children or to the end of the top level. Use `POST /reorder_rules` to change its position after that.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "rule_id": 3,
  "parent_id": 5
}
```
  - `parent_id` (required, int or null): The new parent rule's ID, or `null` for the top level. The key must be present.
- **Success Response** (200): The moved rule object, with `body` and its new `parent_id` and `sort_order`
- **WebSocket Event**: Emits `refresh_rules` with the rule's ID
- **Error Responses**:
  - 404: No rule with that ID
  - 417: `rule_id` missing or not a rule ID, or `parent_id` missing or neither a rule ID nor `null`
  - 422: The new parent doesn't exist, or is the rule itself or one of its descendants

---

#### `POST /reorder_rules`
Set the order of one parent's children. `rule_ids` must list exactly that parent's current children, each once, in the new order. Anything else is refused and nothing changes.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "parent_id": 1,
  "rule_ids": [3, 2]
}
```
  - `parent_id` (required, int or null): The parent rule's ID, or `null` to reorder the top-level rules. The key must be present.
- **Success Response** (200):
```json
{
  "message": "Rules reordered."
}
```
- **WebSocket Event**: Emits `refresh_rules` with `rule_ids`
- **Error Responses**:
  - 417: `parent_id` missing or neither a rule ID nor `null`, or `rule_ids` not a list of rule IDs
  - 422: `rule_ids` has duplicates, or isn't exactly the parent's current children

---

#### `POST /delete_rule`
Delete a rule and every rule under it. There is no undo. The deleted rules, bodies included, are logged with the moderator's name.

- **Auth Required**: Moderator
- **Request Body**:
```json
{
  "rule_id": 2
}
```
- **Success Response** (200):
```json
{
  "deleted_rule_ids": [2, 4]
}
```
  - `deleted_rule_ids`: The deleted rule first, then every rule that was under it
- **WebSocket Event**: Emits `refresh_rules` with the deleted rules' IDs
- **Error Responses**:
  - 404: No rule with that ID
  - 417: `rule_id` missing or not a rule ID

---

### Posts & Roles Permissions

#### `GET /get_posts`
Get posts for a section.

- **Auth Required**: Regular
- **Query Parameters**:
  - `post_section_id` (required): Section ID
- **Success Response** (200): Post data object
- **Error Responses**:
  - 404: Post section not found
  - 417: `post_section_id` not provided

---

#### `GET /get_all_posts`
Get all posts.

- **Auth Required**: Regular
- **Success Response** (200): All posts object

---

#### `POST /update_in_posts`
Update post data.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "posts_data": {...}
}
```
- **Success Response** (200):
```json
{
  "message": "Posts updated successfully."
}
```
- **Error Response**: 417 - Posts data not provided

---

#### `GET /get_permitted_roles`
Get roles permitted for an action.

- **Auth Required**: Regular
- **Query Parameters**:
  - `action_name` (required): Action name
- **Success Response** (200): Permitted roles data
- **Error Responses**:
  - 404: Action not found
  - 417: `action_name` not provided

---

#### `POST /update_permitted_roles`
Update which roles can perform an action.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "action_name": "name",
  "roles": [...]
}
```
- **Success Response** (200):
```json
{
  "message": "Permitted roles updated successfully."
}
```
- **Error Response**: 417 - Missing `action_name` or `roles`

---

### Role Management

#### `POST /set_role_id`
Set Discord role ID for role name.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "role_name": "Moderator",
  "role_id": "discord_role_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Role ID was set."
}
```

---

#### `GET /get_role_id`
Get Discord role ID for role name.

- **Auth Required**: Admin
- **Query Parameters**:
  - `role_name` (required): Role name
- **Success Response** (200):
```json
{
  "role_id": "discord_role_id"
}
```
- **Error Response**: 404 - Role not found

---

#### `POST /delete_role_id`
Delete Discord role ID mapping.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "role_name": "role_name"
}
```
- **Success Response** (200):
```json
{
  "message": "Role ID was deleted."
}
```

---

### Channels & Message IDs

#### `POST /initialize_shop_channel`
Initialize shop Discord channel.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "channel_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Initialized shop channel."
}
```

---

#### `POST /initialize_characters_channel`
Initialize characters channel.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "channel_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Initialized characters channel."
}
```

---

#### `POST /initialize_characters_forum_channel`
Initialize characters forum channel.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "channel_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Initialized characters forum channel."
}
```

---

#### `POST /initialize_static_shop_channel`
Initialize static shop channel.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "channel_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Initialized static shop channel."
}
```

---

#### `GET /get_shop_channel_id`
Get shop channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "id"
}
```

---

#### `GET /get_characters_info_channel_id`
Get characters info channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "id"
}
```

---

#### `GET /get_characters_forum_channel_id`
Get characters forum channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "id"
}
```

---

#### `GET /get_static_shop_channel_id`
Get static shop channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "id"
}
```

---

#### `POST /set_player_message_id`
Set Discord message ID for player.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id",
  "message_id": "msg_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Player message ID was set."
}
```

---

#### `GET /get_player_message_id`
Get player's Discord message ID.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```

---

#### `POST /delete_player_message_id`
Delete player message ID mapping.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "player_id": "id"
}
```
- **Success Response** (200):
```json
{
  "message": "Player message ID was deleted."
}
```

---

#### `POST /set_shop_message_id`
Set shop message ID.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "message_id": "msg_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Shop message ID was set."
}
```

---

#### `GET /get_shop_message_id`
Get shop message ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```

---

### Console Settings

#### `POST /set_inventory_console_message_id`
Set inventory console message/channel ID.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "message_id": "msg_id",
  "channel_id": "ch_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Inventory console message ID set."
}
```
- **Error Response**: 417 - Message ID or Channel ID not provided

---

#### `GET /get_inventory_console_message_id`
Get inventory console message ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```
- **Error Response**: 404 - No inventory console message ID found

---

#### `GET /get_inventory_console_channel_id`
Get inventory console channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "ch_id"
}
```
- **Error Response**: 404 - No inventory console channel ID found

---

#### `POST /set_reserved_items_console_message_id`
Set reserved items console message/channel ID.

- **Auth Required**: Admin
- **Request Body**: Same as inventory console
- **Success Response** (200):
```json
{
  "message": "Reserved items console message ID set."
}
```
- **Error Response**: 417 - Message ID or Channel ID not provided

---

#### `GET /get_reserved_items_console_message_id`
Get reserved items console message ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```
- **Error Response**: 404 - No reserved items console message ID found

---

#### `GET /get_reserved_items_console_channel_id`
Get reserved items console channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "ch_id"
}
```
- **Error Response**: 404 - No reserved items console channel ID found

---

#### `POST /set_shop_generate_console_message_id`
Set shop generate console message/channel ID.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "message_id": "msg_id",
  "channel_id": "ch_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Shop generate console message ID set."
}
```
- **Error Response**: 417 - Message ID or Channel ID not provided

---

#### `GET /get_shop_generate_console_message_id`
Get shop generate console message ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```
- **Error Response**: 404 - No shop generate console message ID found

---

#### `GET /get_shop_generate_console_channel_id`
Get shop generate console channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "ch_id"
}
```
- **Error Response**: 404 - No shop generate console channel ID found

---

#### `POST /set_character_status_console_message_id`
Set character status console message/channel ID.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "message_id": "msg_id",
  "channel_id": "ch_id"
}
```
- **Success Response** (200):
```json
{
  "message": "Character status console message ID set."
}
```
- **Error Response**: 417 - Message ID or Channel ID not provided

---

#### `GET /get_character_status_console_message_id`
Get character status console message ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message_id": "msg_id"
}
```
- **Error Response**: 404 - No character status console message ID found

---

#### `GET /get_character_status_console_channel_id`
Get character status console channel ID.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "channel_id": "ch_id"
}
```
- **Error Response**: 404 - No character status console channel ID found

---

### Static Shop Management

#### `GET /get_static_shop_item`
Get specific static shop item by ID.

- **Auth Required**: Regular
- **Query Parameters**:
  - `item_id` (required): Item ID
- **Success Response** (200): Static shop item object
- **Error Responses**:
  - 404: Item not found
  - 417: `item_id` not provided

---

#### `POST /update_in_static_shop`
Update static shop items.

- **Auth Required**: Admin
- **Request Body**:
```json
{
  "static_shop_data": {...}
}
```
- **Success Response** (200):
```json
{
  "message": "Static updated successfully."
}
```
- **Error Response**: 417 - Static shop data not provided

---

### Date/Time Utilities

#### `GET /convert_real_date_to_in_game_date`
Convert real world date to in-game calendar date.

- **Auth Required**: Regular
- **Query Parameters** (all optional, defaults to current time):
  - `year`: Year
  - `month`: Month (1-12)
  - `day`: Day (1-31)
  - `hour`: Hour (0-23)
  - `minute`: Minute (0-59)
  - `second`: Second (0-59)
- **Success Response** (200):
```json
{
  "year": "ab_year",
  "month": "ab_month",
  "day": "ab_day",
  "hour": "ab_hour",
  "minute": "ab_minute",
  "second": "ab_second"
}
```

---

### Testing

#### `GET /test_bot_communication`
Test bot communication (health check).

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "message": "Success"
}
```

---

#### `GET /test_bot_update`
Test WebSocket update broadcast.

- **Auth Required**: Admin
- **Success Response** (200):
```json
{
  "status": "Update broadcasted to WebSocket clients"
}
```
- **WebSocket Event**: Broadcasts `test_update_event` with test message

---

### Backup

#### `GET /download_all_data`
Downloads the full Firebase database as a JSON file. Used for manual backups.
Further documentation of this endpoint is omitted on purpose.

---

#### `GET /download_sqlite_backup`
Downloads a consistent copy of the SQLite database as a standalone `.db` file. Used for manual backups.
Further documentation of this endpoint is omitted on purpose.

---

#### `POST /upload_backup`
Runs one backup now: uploads a Firebase dump and a copy of the SQLite database to pCloud, as the daily backup does.
Further documentation of this endpoint is omitted on purpose.

---

### Home

#### `GET /`
Homepage.

- **Auth Required**: No
- **Response**: Renders index.html template

---

## WebSocket Events

The server emits these WebSocket events:

| Event | Description | Data |
|-------|-------------|------|
| `refresh_player_messages` | Emitted when session changes | `{"player_ids": ["id1", "id2"]}` |
| `refresh_rules` | Emitted when rules are added, renamed, edited, moved, reordered or deleted | `{"rule_ids": [1, 2]}` |
| `test_update_event` | Test event for debugging | Test message |

---

## Enum Values

### PlayerRole
| Value | Name |
|-------|------|
| 1 | Regular |
| 2 | Moderator |
| 3 | Admin |

### PlayerStatus
| Value | Name |
|-------|------|
| 1 | Banned |
| 2 | Inactive |
| 3 | Active |

### TokenRarity
| Value | Name |
|-------|------|
| 1 | Common |
| 2 | Uncommon |
| 3 | Rare |
| 4 | VeryRare |
| 5 | Legendary |

---

## Rate Limiting

- **Regular users**: 600 requests per hour
- **Bot (with bot_secret)**: 5000 requests per hour
