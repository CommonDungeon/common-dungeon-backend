# Item catalog in SQLite: plan

Drafted 2026-11-12. Updated 2026-11-16 with new shop rules (Q10), filtered item lists (Q11), the `artifact` rarity
(Q13) and the check of v2, and 2026-11-17 with commons in the static shop only (Q12). Implemented so far:
`tools/check_items_json.py`, step 3 (backups, merged into `main` 2026-12-23), step 4 (Alembic, merged into `main`
2026-11-17), step 5 (prod's volume), step 6 (DEV's Firebase prefix, merged into `main` 2026-12-23), step 7 (maintenance
mode, merged into `main` 2026-12-23), step 8 (2026-12-23), step 9 (2026-12-23), step 10 (2026-12-30), step 11
(2026-12-30) and step 12 (2026-12-31). Step 2 is done too: the friend's v4 is accepted as a fixed copy (2026-12-23,
changed once in step 11).

## How to use this plan

- Do one step per Claude Code session. Start the session with: `Do step N of docs/item-catalog-migration-plan.md`.
- The session reads this whole file, then the files its step names. "Context" holds the facts gathered so far, so a
  session doesn't have to find them again. The code still wins over this file: check anything the step depends on.
- A session doesn't commit: it leaves its changes uncommitted for the user to review. It ends with the step's row for
  "Status" (status, date, branch) and the text for the step's "Outcome" line, with what later steps need to know.
  Both go into this file once the user has reviewed and committed. Answers to the questions go in "Decisions".
- Steps marked **(you)** need the user. Claude's auto mode can't write Fly secrets or run commands on prod machines.
- Git: the global rules apply. One commit per branch, amended while unpushed. Run `git status -sb` before every amend.
  Ask before rewriting a pushed commit. Steps 3, 4, 6 and 7 each get a short branch off `main`, and steps 8 to 10
  share `new_item_data`. Merge a prerequisite into `main` before rebasing `new_item_data` on it.
- This file and `tools/check_items_json.py` are committed on `new_item_data` only (2026-11-17), so a branch off
  `main` doesn't have them. A session for step 3, 4, 6 or 7 reads the plan before switching branches, or with
  `git show new_item_data:docs/item-catalog-migration-plan.md`. Step 14 deletes the checker.
- Only step 13 writes to prod's Firebase or prod's database. Dry runs use dumps, scratch SQLite files and an in-memory
  Firebase fake.

## Goal

1. Replace the item catalog with the friend's new JSON, once it passes the checks.
2. Move the catalog from Firebase `all_items2` into SQLite. The shops pick their items by `always_available` and
   `banned` instead of `rarity_level` (Q10), through item lists that take filters (Q11).
3. Add every item players own that isn't in the catalog to SQLite as well: one row per name, kept out of the shops.
4. In Firebase, store inventories, reserved items and magic shop entries as references to SQLite items, plus each
   copy's own fields. Every purchase from then on does the same.
5. Keep every API response the same shape, so the website and the Discord bot need no changes.

## Context (2026-11-12)

- **Catalog:** Firebase `all_items2`, 892 items keyed by name. It's at the root, without an environment's
  prefix, so test and prod share the catalog. `provider/itemsprovider.py` caches the minor and static-shop lists in memory.
- **Item fields:**
  - `name`
  - `description`
  - `price`: a string, mostly "undetermined"
  - `rarity`: one of 5 values; 51 items have it capitalized
  - `rarity_level`: exactly "minor" or "major", taken from the magic item tables of Xanathar's Guide to Everything
    (p. 141 lists Immovable Rod as minor, for example). With the rarity, it sets the token price: a major item costs twice
    as many tokens as a minor one, except commons, which cost 1 either way. Today it also picks the shop.
  - `attunement`, `consumable`, `official`, `banned`, `always_available`
  - `variants`: on 5 items
- **Shops today:**
  - The static shop sells every `minor` item plus every `always_available` one, and doesn't check `banned`.
  - The magic shop draws from the `major` items, and skips the banned and the `always_available` ones itself
    (`controller/magicshop.generate_random_shop_list`). It also skips legendaries whose name matches `+4`, "until
    banning is implemented".
  - It draws one item per character, of the character's tier, then fills up to 20 with uncommon to legendary items.
    No tier draws commons (`utils.level_to_rarity_ordinal`), so a common item is never drawn.
  - So a major common that isn't `always_available` is in neither shop: 43 on 2026-11-16, among them Feather Token,
    Bottle of Boundless Coffee and the Imbued Woods.
- **Tokens:** players hold tokens for the 5 rarities only (`model/player.py`). Buying, refunds, bundles and token
  conversion all work per rarity.
- **Where copies live:** every purchase copies the whole item into `{prefix}/player_inventories/<player_id>`, a list.
  Full copies also sit in `{prefix}/players/<id>/reserved_items` and in `{prefix}/magic_shop_items` (20 items). The
  legacy `staticshop`, keyed by Discord message id, is out of scope.
- **Fields of each copy:**
  - Every entry has `quantity` and `index`. 96 entries have `current_holder`, 14 have `sellable: false`, and 1 has a
    `variant`.
  - `controller/characters.add_single_quantity_item_to_inventory` stacks copies that share name + sellable + variant.
  - Refunds use the copy's rarity.
- **Prod data in the 2026-05-28 dump:**
  - 952 inventory entries across 37 players, with 408 distinct names.
  - 86 of those names aren't in the catalog. 4 differ from a catalog name only in capitalization. 100 are dummy items
    made by `add_dummy_item_to_inventory`, with the description "*dummy item has no description*".
  - For 106 names, the copies differ between players, mostly in their descriptions.
  - 6 entries have a different rarity than the catalog item of the same name.
  - Players have 20 reserved items.
- **Prod data in the 2026-11-16 dump**, which the user downloaded into the repo root
  (`2026_11_16_15_47_51_firebase_backup_all_data.json`, gitignored):
  - 1,019 inventory entries across 39 players, 20 reserved items and 20 magic shop items: 440 distinct names.
  - Against v2: 369 names match exactly and 5 only ignoring capitalization. 66 don't match, 33 of which exist only
    as dummy items. A draft merge map for the 66 is in step 10.
  - 229 owned copies (69 names) have another rarity or `rarity_level` than their v2 item (Q3).
  - `all_items2` still equals the October export.
  - Its `last_backup` is 2026-05-08, though pCloud has dumps up to 2026-05-28. That's a lead for step 3.
- **Refunds:** selling an item back (`/sell_item_from_inventory`) returns its token price minus 2, and at least 1
  (`utils.original_token_price_to_refund_price`). The price comes from the copy's own rarity and `rarity_level`.
- **Code that writes inventories:** `controller/characters.py`, through
  `provider/charactersprovider.add_or_update_players`, then `source/playerssource.update_in_players`. In
  `characters.py`: adding, subtracting, refunding and removing by index, `set_item_current_holder`, and
  `add_dummy_item_to_inventory`.
- **Code that reads inventories:**
  - `playerssource.assemble_player` returns raw dicts, which endpoints such as `/get_player?include_inventory=true`
    send out as they are.
  - `charactersprovider.map_player_object` turns the dicts into model objects.
- **Shops:** `controller/magicshop.sell_item_general` and `controller/staticshop.sell_item` handle purchases.
  `/set_in_magic_shop` takes raw item objects from the bot.
- **The random shop on the website** (`main` and prod since 2026-12-30, PR #36). Until then it was sold only in Discord.
  - `/get_magic_shop_items` adds `price_in_tokens`, and `/buy_magic_shop_item_by_index` takes an optional `item_name` and
    `variant`. If another item is at that index by now, it answers 409 and sells nothing.
  - A sale writes the shop only if the item's quantity is limited. Writing it also sets `magic_shop_last_date`, from which
    the bot calculates when to post the next shop: Thursday 00:00 and Sunday 12:00.
  - The bot buys by index only, from the list in its Discord message. So a new shop has to come from the bot's
    `$shop.generate.<levels>`, which posts a new message. After a bare `POST /generate_magic_shop`, the message would still
    list the old items.
- **SQLite:** see "SQLite" in CLAUDE.md. There is one pooled connection, and no Firebase or other network I/O may
  happen inside `database.session_scope()`. Each environment has its own SQLite file and, since step 6,
  its own Firebase prefix: `/dev`, `/test`, or the root for prod.
- **Data on disk:**
  - Full dumps are in `~/pCloudDrive/DnD/common_dnd/development/bot_firebase_backup/`. The newest is from 2026-05-28,
    when the daily backup stopped (step 3 has the cause). The user's 2026-11-16 dump is in the repo root, for now.
  - The October export `…/development/all_items_2.json` matched the live `all_items2` on 2026-11-12.
- **The checker:** `tools/check_items_json.py` checks a catalog JSON in three ways: format, a dry run through the
  current Firebase-based code, and a comparison with the current data. With `--old firebase` it reads the live data,
  read-only.
  - Since 2026-11-16 it checks the new catalog against Q8, Q10, Q12, Q13 and Q15, not today's code. Its dry run replaces the
    Firebase list queries with stand-ins for step 8's filters. It reads the old catalog with today's rules, and
    reports what moves between the shops.
  - Claude's auto mode refused the `--old firebase` read on 2026-11-16. Either the user runs it, or the check uses the
    October export plus the newest dump's players, merged into one file (see step 2's v2 outcome).

## Decisions

| # | Question | Recommendation | Decided |
|---|---|---|---|
| Q1 | Does anything besides this backend read or write the Firebase items, inventories, reserved items or magic shop directly (website, Discord bot, Android app)? And what do the website and the bot use `/get_all_minor_items`, `/get_all_major_items` and `/get_all_static_shop_items` for? After Q10, minor and major no longer mean static and random shop. | Only you know | Partly, 2026-11-16: the website doesn't use `/get_all_minor_items` or `/get_all_major_items`. The bot's calls to them, and its own shop generation, are dead code: the magic shop is generated here (`/generate_magic_shop`). Both endpoints go in step 8. 2026-11-17: nothing besides this backend reads or writes those Firebase paths, so step 9 needs no changes in other clients. Which static-shop endpoint the website uses no longer matters: step 8 keeps both. 2026-12-23, by the user: the bot's `$staticshop.init` still calls `/get_all_minor_items`, and is meant to fail, because the static shop is no longer used in Discord. The endpoint stays removed, and the bot stays as it is. |
| Q2 | Where do items live in SQLite? | A standalone `item` table. Items are flat and referenced by id, and the Element Tree is for hierarchical documents. The alternative is an Element Tree node type with an `item` payload table, like `rule`. | 2026-11-17, by the user: a standalone `item` table. The Element Tree is a separate thing. |
| Q3 | When copies are merged by name, whose data wins? | Changed 2026-11-16, after the 2026-11-16 dump: the catalog row for the item's data (description, attunement, …), but each inventory entry keeps the `rarity` and `rarity_level` it was bought at, and refunds use them, as today. If refunds used the row's price instead, v2's minor/major changes would let 123 copies sell back for more than they cost: 111 uncommon copies bought for 3 tokens would refund 4, and 12 rare ones bought for 4 would refund 6. 31 others would refund less, for example 1 instead of 4. | 2026-11-16, by the user |
| Q4 | How are names unique? | Ignoring capitalization. Near-duplicates (typos) are merged through a merge map reviewed in step 11. | 2026-11-17, by the user: accepted. 2026-12-30, by the user: only the same item spelled differently, or a variant of a catalog item, is merged. An owned item that may be a different one keeps its name and its own row (step 10). |
| Q5 | DEV and TEST share Firebase `/test` but not SQLite, so item ids would clash | Give DEV its own Firebase prefix, `/dev` (step 6). | 2026-11-17, by the user: accepted. |
| Q6 | What happens to items players own that aren't in the catalog? | Same table, with `in_catalog = false`, never in the shops. Items removed from the catalog are kept the same way. | 2026-11-17, by the user: accepted. |
| Q7 | Is the old inventory format still read after the cutover? | Read both formats until the cleanup (step 14), and write only references. | 2026-11-17, by the user: accepted. |
| Q8 | Does the catalog keep items the shops can't sell? These have a rarity outside the 5 (`unknown`, `unknown (magic)`, `varies`, and `artifact` before Q13) or an empty `rarity_level`. In v2 they are all banned, except the 113 without a `rarity_level`. | Changed 2026-11-16, after Q10: yes, if they're banned. An item that isn't banned needs one of the 5 rarities and `minor` or `major`, because that's its price. A banned item may have any rarity and no `rarity_level`, since no shop gets it. The `item` table enforces this (step 8). | 2026-11-16, by the user |
| Q9 | Does the new catalog go into Firebase `all_items2` before the SQLite cutover, or only through step 8's importer? | Only through the importer. Then names with `.` and the single 7.5 MB Firebase write stop mattering, and step 10 matches players' copies against one catalog. Also, the friend's catalog is made for Q10's shop rules, which today's Firebase code doesn't have. | 2026-11-17, by the user: accepted. |
| Q10 | Which items go in which shop? | The static shop sells the items that are `always_available` and not banned. The random shop draws from every other item that isn't banned. Banned items are in neither. `rarity_level` only sets the price. | 2026-11-16, by the user. Q12 adds, 2026-11-17: every common that isn't banned is `always_available`, so commons are only ever in the static shop. |
| Q11 | How do the shops get their items? | The functions that return item lists take filters (`banned`, `always_available`, `rarity`, `rarity_level`, …), and the shops ask for exactly the items they may use. The random shop never receives banned items, so it doesn't filter them out (step 8). | 2026-11-16, by the user |
| Q12 | Under Q10, a common item can be bought only if it's `always_available`, because no tier draws commons from the random shop. In v2 that leaves 210 commons unbuyable, among them Potion of Healing and 48 others the static shop sells today. After Q15, 163 are left. | The friend marks every common the static shop should sell as `always_available`. The random shop keeps not drawing commons. | 2026-11-17, by the user, replacing a misunderstood answer of 2026-11-16 (commons in the random shop's filler slots): every common that isn't banned is in the static shop, minor or major, and never in the random shop, filler slots included, as today. It's enforced in the data: a common that isn't banned must be `always_available`. The checker reports it as an error, and the `item` table refuses it (step 8). A common the shop shouldn't sell gets banned. Today's 43 major commons that no shop sells join the static shop: 40 through v3, and the other 3 are banned in v2. |
| Q13 | Should `artifact` be a rarity? It's an official D&D rarity. The user suggested it on 2026-11-16. | Yes, as a sixth value the catalog may store. Artifacts stay banned until they have a price: players have no artifact tokens. The choices then are a new artifact token type, which touches buying, refunds, bundles and token conversion, or a price in legendary tokens. v2 has 95 artifacts, all banned. | 2026-11-17, by the user: `artifact` is a rarity the catalog may store, and artifacts stay banned. No price is planned: the user doubts they'll ever be sold for tokens. |
| Q14 | If step 13 imports today's `all_items2` instead of the friend's catalog, Q10 shrinks its static shop from 188 items to 34. | The importer's `--legacy-shops` sets `always_available` on every minor item and every common, and bans every `+4` item. Today's shops stay as they are, except that today's 43 major commons that no shop sells join the static shop (Q12, step 8). | Follows from Q15, 2026-11-16 |
| Q15 | Which items start out `always_available`? Q10 makes it the only way into the static shop. | | 2026-11-16, by the user: every minor item that isn't banned, plus the ones already marked, plus every common (Q12, 2026-11-17). The static shop then starts out as today's rule would build it from the new catalog. Later the friend curates it freely through `always_available`. The friend applies it in v3, after giving the 113 items their `rarity_level`. |
| Q16 | v2 changes the rarity or `rarity_level` of 149 items we already price. Whose values win? | | 2026-11-16, by the user: ours. Today's catalog follows Xanathar's Guide to Everything (its p. 141 lists Immovable Rod as minor, and v2 makes it major). For items it lacks, the rarity players' copies were bought at. The friend restores them in v3; the checker warns about every difference from today's catalog. 2026-12-23, by the user: the 70 minor values the friend kept in v3 are accepted. In v4 the friend put 34 of them back to major, and 36 stay minor (step 2). |
| Q17 | v2 bans 15 items that players own, none of which is banned today. | | 2026-11-16, by the user: items players own shouldn't be banned, or at least most of them. The friend reviews each one; the checker lists them. 2026-12-23, by the user: the 14 owned items that v3 and v4 ban stay banned (step 2). |

## Status

| Step | What | Needs | Status |
|---|---|---|---|
| 1 | Decide Q1–Q17 | | done 2026-11-17 |
| 2 | Check the friend's JSON | the JSON | done 2026-12-23 on `new_item_data`: a fixed copy of v4 is accepted, with 0 errors. Run it again for each new version |
| 3 | SQLite backups; fix the Firebase backups | 1 | done 2026-11-17 on `sqlite_backups`, merged into `main` 2026-12-23; verified on prod instead of test |
| 4 | Alembic | 1 | done 2026-11-17 on `alembic`; test and prod get stamped at their next deploy |
| 5 | Prod runs on its SQLite volume | | done by 2026-10-23 (found 2026-11-17) |
| 6 | DEV gets its own Firebase prefix | 1 (Q5) | done 2026-12-23 on `dev_firebase_prefix`, merged into `main` the same day |
| 7 | Maintenance mode | | done 2026-12-23 on `maintenance_mode`, merged into `main` the same day |
| 8 | `item` table, SQL catalog, importer, shop rules | 1, 4 | done 2026-12-23 on `new_item_data` |
| 9 | Inventories, reserved items and the magic shop as references | 6, 8 | done 2026-12-23 on `new_item_data` |
| 10 | Migration script | 9 | done 2026-12-30 on `new_item_data` |
| 11 | Dry run on a fresh prod dump | 2, 10 | done 2026-12-30 on `new_item_data` |
| 12 | Rehearsal on the test app | 3, 7, 11 | done 2026-12-31 on `new_item_data` |
| 13 | Prod cutover | 3, 4, 5, 12 | done 2026-12-31 on `new_item_data` |
| 14 | Cleanup | 13, then ~2 weeks | todo |

Steps 3 to 7 don't depend on each other: run them in any order, alongside step 8.

## Steps

### 1. Decide Q1–Q17

This can be a short session, or no session at all: fill in the "Decided" column. Where a decision differs from the
recommendation, note what that changes in steps 8 to 10. Q1 decides whether step 9 also needs changes in other clients.
Q8 and Q9 came out of step 2's check of v1, and decide what the friend's next version must fix. Q12 to Q17 came out
of v2's check, and Q15 to Q17 decide what v3 must change.

Outcome: all decided by 2026-11-17, every recommendation accepted except:
- Q12: the user first chose commons in the random shop's filler slots, then said on 2026-11-17 that they had misread
  the question. Now every common that isn't banned is `always_available`, and commons are never in the random shop.
  Steps 8 and 13 have that.
- Q13: artifacts stay banned for good, with no token price planned.
- Q1: only this backend touches the item, inventory and magic shop paths in Firebase, so steps 9 and 10 change no
  other client.

### 2. Check the friend's JSON

Run this whenever a version of the JSON arrives, and again for each new version.

1. Save the file outside the repo, since `*.json` is gitignored. For example:
   `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/<date>.json`. Never edit it in place: fixes go into a
   copy.
2. Compare against fresh data: a full dump from `GET /download_all_data` (see README), or `--old firebase`
   (read-only).
3. Run the checker and keep its report:
   `venv/bin/python tools/check_items_json.py <json> --old <dump or firebase> --full > <json>.report.txt`
4. Send the errors back to the friend, or fix them with the user in a copy.
5. Go through every warning with the user. The important ones:
   - always-available or hand-added items that were removed
   - items that move between the shops, or can't be bought any more (Q10, Q12)
   - rarity changes, which change token prices
   - changes to `banned`
   - renames
   - items players own that would leave the catalog, or whose new entry can't be priced

   Record the warnings that were accepted under "Outcome".
6. Once step 8 exists, also run the importer's dry run on the JSON.

**Done when:** there are 0 errors, every warning is accepted or fixed, and the path and sha256 of the accepted file are
recorded below.

The cutover doesn't have to wait for this step: step 13 can import the current `all_items2` with `--legacy-shops`
(Q14) instead, and the new catalog can go in later through the step 8 importer.

Outcome:

**v1, received 2026-11-12. Not accepted.**

- **The file:** `docs/items_2026.json`, gitignored and never archived; v2 replaced it in place on 2026-11-16, so only
  its sha256 is left: `c702c93d744b3c4dd9df7316e97f1bbc5ffe5939939923ab3568f9638f432436`. Its shape is `{"items_2026": {name: item}}`,
  which the checker now accepts. It holds 6,428 items against today's 892, and is most of 5etools, mundane gear
  included. 4,597 items are banned.
- **The run:** checked against `--old firebase` (prod players) on 2026-11-12. 4 errors, 10 warnings.
- **Errors.** Loaded as it is, the file would break both shops:
  - 2,031 items have a rarity outside the 5, and 3,009 have `rarity_level: ""`.
    - 119 of the bad-rarity items are major. `get_all_major_items` maps every major item before the magic shop skips
      the banned ones, so magic shop generation fails every time.
    - 4 static-shop items can't be priced, so `/static_shop_items` fails: Alchemist's Doom, Barking Box, Potion of
      Mind Control and Vial of Stardust.
    - This is Q8.
  - The 10 new `Spell Scroll Level 0`–`9` have `rarity_level: "MINOR"` and capitalized rarities. Meanwhile the
    current `Spell Scroll (… Level)` items move to major. In Firebase the static shop would sell no spell scrolls.
  - 8 names contain `.`: 4 Carpets of Flying and 4 cloths. This only matters in Firebase (Q9).
- **Warnings still to go through:**
  - **Descriptions:** 4,127 run their paragraphs together ("requires an action.If the bag"). Today's catalog
    separates paragraphs with `\n`.
  - **Banned:** 105 current items become banned: 99 major and 6 minor, including the Deck of Many Things cards. Deck of
    Wonder becomes unbanned. 6 banned items still sit in the static shop, which doesn't check `banned`.
  - **Shops:**
    - The static shop goes from 188 items to 142: 117 leave and 71 join. 72 items move from minor to major, among
      them Bag of Holding, Immovable Rod and every spell scroll and Scroll of Protection. 17 potions and similar items
      move from major to minor.
    - 124 current items get an empty `rarity_level`. That takes them out of both shops, and 78 of them aren't banned.
    - The random shop's pool grows from 632 items to 1,295.
    - A move between minor and major doubles or halves the token price, except for commons.
    - 14 items are both minor and `always_available`, so the static shop lists them twice.
  - **Removed (36):**
    - 28 "<weapon> +4" items
    - `Ammunition (+1/+2/+3) (Per)`, replaced by `+N Arrow`, `+N Crossbow Bolt` and so on
    - `Luck Blade (Per Charge)` and `Nine Lives Stealer (Fully Charged)`. Both remain under their plain names.
    - Hand-made duplicates: `Sunblade` (`Sun Blade` stays), `Oath bow` (`Oathbow` stays) and `Goldean Lion`
  - **Renamed:**
    - The 4 Carpets of Flying gain dots.
    - `Adamantine Armor` is split into specific armors. The checker wrongly pairs it with `Adamantine Arrow`.
  - **Owned by players and leaving the catalog:** `Adamantine Armor` (8 players) and `Sunblade` (1). Step 11's merge
    map needs both.
  - 203 placeholder descriptions, all on banned items.
- **Asked of the friend for v2:**
  - every item gets one of the 5 rarities and `minor` or `major`, or leaves the file (Q8)
  - spell scrolls: lowercase `minor` and lowercase rarities; old or new names, but not both in different shops
  - restore the paragraph newlines
  - confirm the intent of the bans, the minor/major moves and the items that leave both shops
  - unban or move the 6 banned static-shop items
  - say what replaces `Adamantine Armor`

**v2, received 2026-11-16. Not accepted.**

- **The file:** `docs/items_2026.json` again, in the same shape, with sha256
  `3258cbe7783b9ec80d891f0838485acd33d338f58a81f1101945305465794553`. Archived as
  `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/2026-11-16_items_2026_v2.json`, with the checker's
  `--full` report next to it (`….report.txt`). It has 5,751 items: 3,864 banned and 43 `always_available`.
- **The run:** checked with the shop rules of Q10 (the checker was changed for them that day) and Q13's `artifact`.
  Claude's auto mode refused the read of live Firebase, so the comparison used a merge of the October export, which
  matched the live catalog on 2026-11-12, and the players, inventories and magic shop of the 2026-05-28 dump. Result:
  1 error, 15 warnings. Rerun the same day against the user's 2026-11-16 dump, with the same findings; the player
  numbers below are from that dump.
- **Fixed since v1:**
  - Every item that isn't banned has one of the 5 rarities. Under Q8's new recommendation, the 1,258 banned items
    with other rarities, and the 628 banned items without a `rarity_level`, are fine.
  - All 95 artifacts are banned, so Q13 changes nothing for v2.
  - Spell scrolls keep their current names, and are minor and `always_available`. No name contains `.`.
  - No banned item is `always_available`, and every `+4` item is banned.
- **Error:** 113 items that aren't banned have `rarity_level: ""`: 56 rare, 33 common, 14 uncommon, 9 very rare and 1
  legendary. Players own 12 of them, for example Clockwork Amulet (10 players) and Clothes of Mending (7).
- **Second error, since Q12 changed on 2026-11-17:** 210 commons that aren't banned lack `always_available`.
- **The shops under Q10, before Q12 and Q15 were decided:**
  - **Static shop:** 188 items today, 43 in v2.
    - 104 move to the random shop, among them 26 of today's 28 static-shop potions, Bag of Beans, Immovable Rod,
      Portable Hole, the Scrolls of Protection, Sending Stones and 18 of the +1 to +3 class items.
    - 54 can't be bought any more. 49 are commons (Q12), among them Potion of Healing and Potion of Climbing. The other
      5 are banned: 4 Devastation Orbs and Orc Stone.
    - In 6 "+N" families only the +3 is `always_available`: Moon Sickle, Rhythm-Maker's Drum, Rod of the Pact Keeper,
      Shield, Sling Bullet and Spiked Armor. In the other families it's the +1, so this looks like a mix-up. Today all
      +1 to +3 class items are `always_available`.
  - **Random shop:** 632 drawable items today, 1,554 in v2 (406 uncommon, 579 rare, 363 very rare, 206 legendary).
    - 56 leave it: 47 because they become banned, among them Spelljamming Helm, Dawnbringer and Azuredge, 8 because
      they have no `rarity_level`, and `Adamantine Armor`, which is removed.
    - Its pool also holds 177 commons, which are never drawn (Q12).
- **Other warnings:**
  - **Descriptions:** 3,374 still run their paragraphs together (852 of them not banned), against 4,127 in v1.
    Apparatus of Kwalish, Mace of Smiting and Tearulai have unconverted 5etools tags. 13 descriptions are
    placeholders, all on banned items except Backpack Parachute.
  - **Banned:** 55 current items become banned, and Deck of Wonder becomes unbanned.
  - **Rarity and rarity_level:** 147 changes, and with them token prices. For example, Bag of Holding goes from
    uncommon minor to uncommon major (3 tokens to 6).
  - **Variants:** `+1 Weapon`, `+2 Weapon` and `+3 Weapon` get 44 variants each.
  - **Removed:** the same 36 as in v1.
  - **Owned by players:**
    - `Adamantine Armor` (8 players) is still split into specific armors, and the checker still wrongly pairs it with
      `Adamantine Arrow`. `Sunblade` (1 player) is removed.
    - Master's Amulet (1 player) is banned with rarity `unknown (magic)`, so step 10 can't link that copy to it.
- **After the decisions on Q12 and Q15** (same day, under Q12's first answer, which 2026-11-17 replaced): a copy of
  v2 with Q15 applied checks as follows:
  - The static shop has 296 items, against 188 today.
    - 63 move to the random shop, because v2 made them major or dropped their `always_available`: Immovable Rod,
      Portable Hole, Bag of Beans, the 18 "+N" class items, and others.
    - 50 move from the random shop to the static shop, because v2 made them minor, so they're always buyable:
      Tome of Clear Thought, Tome of Understanding, Tome of Leadership and Influence, Scroll of Tarrasque Summoning,
      the Spell Gems, and others.
    - 13 leave it only because they have no `rarity_level`, and 5 because they become banned.
  - The random shop can draw 1,478 items, 130 of them commons for the filler slots. 56 leave it, as above.
  - The error, the warnings on descriptions, and the owned items stay as above.
- **After Q16 and Q17, and Q12's new answer** (2026-11-16, rerun 2026-11-17): the checker, run on a copy of v2 with
  our rarity values restored, the owned items unbanned, and `always_available` on every common and every minor item
  that isn't banned, against the 2026-11-16 dump. That copy is what v3 should be, apart from the 89 open
  `rarity_level`s and the text fixes.
  - The static shop has 441 items and the random shop 1,390 drawable ones, against 188 and 632 today. 18 of the 441
    are commons among the 89 without a `rarity_level`, which can't load until they get one.
  - 40 of today's 43 major commons that no shop sells join the static shop. The other 3 (Cuddly Strixhaven Mascot,
    Sekolahian Worshiping Statuette, Strixhaven Pennant) are among v2's new bans.
  - Left to move: the 18 "+N" class items that v2 takes out of the static shop (item 5 below), and the 5 static-shop
    items v2 bans (4 Devastation Orbs, Orc Stone).
- **For the friend, for v3** (the user sends it): in
  `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/`, `2026-11-16_items_2026_v2.for_friend.txt` lists every
  item, and `2026-11-16_rarity_patch.json` holds item 1's values as `{name: {rarity, rarity_level}}`.
  - To do, in this order:
    1. restore our rarity and `rarity_level` on 149 items (Q16): 146 from today's catalog, 3 from players' copies,
       Master's Amulet's rarity among them; this fills 24 of the 113 empty `rarity_level`s
    2. `minor` or `major` for the other 89: suggestions for 64 (13 Cast-Off armors minor, 44 Vicious +1 weapons
       major, 2 Fungal Spores armors minor, and 5 other commons minor, where either value works), 25 left to the friend
    3. unban the 15 items players own, unless there's a reason (Q17)
    4. then Q12 and Q15: `always_available` on every common, minor or major, and on every minor item, that isn't
       banned (in v2, 210 commons and 206 other minor items lack it)
    5. `always_available` on the "+N" class items: all three per family as today, or only the +1 (v2 keeps one, and
       the +3 in 6 families)
    6. the paragraph newlines on 852 items, 3 unconverted tags, 1 placeholder description
    7. `Adamantine Armor` (Claude suggested a generic item with the specific armors as variants), and 3 merge-map
       questions: Armor of Necrotic Resistance, Crystal Blade (Rapier), Fine Clothes of Mending
  - To confirm: the 45 new bans on items nobody owns, the unbanned Deck of Wonder, and the 37 removed items.
  - For information: the 59 merge-map matches Claude made.

**v3, received 2026-12-04. Not accepted; v4 replaced it.**

- **The file:** `docs/items_2026_v3.json`, sha256 `f56fe4dabfb20c75206c7bd3541d4fef67e9b1c2ef109959483485faca11769c`,
  2,435 items. Archived with its report as `…/items_catalog_v2/2026-12-04_items_2026_v3{.json,.report.txt}`.
- **The run:** 3 errors, 13 warnings against prod's 2026-12-03 backup, and checked again on 2026-12-23 against the
  2026-12-22 one. All 3 errors were mechanical:
  - 170 banned items with `rarity_level: null`. That's no longer an error: step 8's importer takes it.
  - 14 items with text in `attunement`: 11 Spell Gems, Ring of Shooting Stars, Nine Lives and Dragon Thighbone Club
  - 3 rarities outside the 5: Master's Amulet, Silvered Ammunition and Silvered Weapon
- **Shops:** 404 items in the static shop and 700 drawable ones in the random shop, against 188 and 632 today.
- The friend skipped most of Q16 and Q17: 70 items that are major today stayed minor, and 14 owned items stayed
  banned. v3 also dropped `Ammunition (+1/+2/+3) (Per)`, which the static shop sells today.
- **Decided by the user, 2026-12-23:**
  - Q16: the friend's 70 minor values are accepted. For 64 of the 76 minor/major differences, today's major comes
    from the old importer's default (`itemssource.extract_rarity_level`: no 5etools `tier` means major), not from
    Xanathar's. Mariner's Armor isn't one of the 70 and goes back to minor.
  - Q17: the 14 owned items stay banned: Badge of the Watch, Blackstaff, Elemental Gem, Hell Hound Cloak, Infiltrator's
    Key (Exalted), Lord's Ensemble, Mind Lash, Mizzium Apparatus, Mizzium Armor, Night Caller, Pyxis of Pandemonium,
    Scorpion Armor, Spear of Backbiting and Wildspace Orrery. Players keep their copies and can sell them back, but
    nobody can buy another.

**v4, received 2026-12-23. Accepted as a fixed copy.**

- **The file:** `docs/items_2026_v4.json`, sha256 `8ed39110b5b54770801773ae488d18ebb7e18f64c18f44d1a1357aeb30762d30`,
  2,438 items, 1,247 of them banned. Archived with its report as
  `…/items_catalog_v2/2026-12-23_items_2026_v4{.json,.report.txt}`.
- **The run:** 1 error, 11 warnings against prod's 2026-12-22 backup. The importer's dry run on a scratch database
  refuses the same 28 items: commons the friend unbanned without `always_available` (Q12).
- **Against v3:** 3 items added, none removed, 231 changed. The friend unbanned 89 items, banned 6 (Heartstone, the
  generic Quaal's Feather Token, and Cast-Off Breastplate, Chain Mail, Ring Mail and Scale Mail), and brought back the
  +1/+2/+3 ammunition as the static shop sells it today.
- **v3's findings:** all 3 errors are fixed, and so are Mariner's Armor and Backpack Parachute. Still there: the double
  spaces in Vicious Weapon's variants, Adamantine Ammunition's variants glued into one string (it's banned), and Second
  Fiddle, which is minor but not `always_available`.
- **Q16:** the friend put 34 of the 70 back to today's major (12 random shop, 14 static shop, 8 banned) and left 36
  minor. Of those 36, 4 are banned, 9 are commons, which cost 1 token either way, and 23 cost half of today's price.
- **Q17:** the same 14 owned items are banned. v4 unbans none of them and bans no other owned item.
- **Found in v4, and already in v3:** 35 items that aren't used up are `consumable: true`, among them 7 Moon-Touched
  swords, Orb of Direction and Obsidian Flint Dragon Plate. Both shops take the tokens for a consumable without adding
  it to the inventory (`sell_item`, `sell_item_general`), so buyers would get nothing recorded. The checker lists this
  only as a note.
- **Shops:** with the 28 commons fixed, 420 items in the static shop and 771 drawable ones in the random shop.
  - The static shop keeps 183 of today's 188 items. The other 5 are banned: 4 Devastation Orbs and Orc Stone.
  - Of the 632 items today's random shop can draw, 538 stay, 31 move to the static shop, 58 are banned, and 5 hand-made
    duplicates are removed, of which only `Sunblade` is owned (step 10's merge map). The 28 `+4` weapons, which today's
    shop never draws, are removed too.
- **The accepted file:** `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/2026-12-23_items_2026_v4_fixed.json`,
  sha256 `04d3ded78df3736ea4748c4154fe4cb96a68832b1e1fe4a510bc17bac8762f18`, with its report next to it. 0 errors, 10
  warnings, and the importer's dry run takes all 2,438 items. The static shop has 417 items and the random shop 764
  drawable ones (157 uncommon, 277 rare, 189 very rare, 141 legendary). It changes 88 items of v4:
  1. `always_available: true` on the 28 commons
  2. `consumable: false` on the 35 lasting items: today's value for the 20 that today's catalog has. Two of those,
     Veteran's Cane and Pot of Awakening, do get used up in the end, but keep today's value.
  3. `consumable: true` on 3 drinks: Orostead Iced Tea (Common) and (Very Rare), Aged Goodberry Wine
  4. the lost line breaks on 7 items
  5. variant names: Vicious Weapon's double spaces, "War of Warning" (War Pick), a duplicate each in Forcebreaker
     Weapon and Scepter Weapon, and Adamantine Ammunition's glued string
  6. `banned: true` on 10 group entries ("Multiple variations of this item exist") that were sold next to their specific
     versions: Bag of Tricks, Crystal Ball (Legendary Version), Dragon Scale Mail, Imbued Wood Focus, Manual of Golems,
     Orb of Shielding, Ring of Elemental Command, Ring of Resistance, Scroll of Protection and Sword of Answering
- **Decided by the user, 2026-12-23:** ban those 10 group entries, and leave the rest as the friend wrote it, to be fixed
  if the need arises:
  - 14 major items stay `always_available`: the 10 Spell Gems, Balloon Pack, Mask of the Beast, Paper Bird and Sensory
    Stone.
  - Obsidian Flint Dragon Plate and Forcebreaker Wooden Staff stay minor and `always_available`.
  - Cast-Off Breastplate, Chain Mail, Ring Mail and Scale Mail stay banned.
  - 16 minor items stay out of the static shop (Q15).
  - Black Chromatic Rose stays major and in the random shop, unlike the other 4 roses.
- **Also accepted by the user, 2026-12-23:** the bans on 56 of today's items that nobody owns (53 of them are in a shop
  today), Deck of Wonder's unban, and the 33 removed items. With that, every warning is accepted.
- **Replaced 2026-12-30** by `2026-12-30_items_2026_v4_fixed.json`, which is the same without `Elemental Gem` (step 11).
- **For later steps:**
  - The next version has to start from the newest fixed copy. The importer makes its file the whole catalog, so a fix that
    isn't in the file is undone by the next import.
  - Step 9: both shops also skip the inventory for any name with "potion", "scroll" or "ammunition" in it, whatever
    `consumable` says. That hits two lasting items: Alchemist's Potion Belt and Nether Scroll of Azumar. Every other
    item on sale with such a name is `consumable`, so the name check can go.
  - Step 11: the draft merge map still fits this catalog, except for two entries. `Adamantine Armor` is in the catalog
    again, and `Admantine Plate` becomes `Adamantine Armor` with the variant `Adamantine Plate Armor`. `Crystal Blade
    (Rapier)` can become `Crystal Blade` with the variant `Crystal Rapier`. Armor of Necrotic Resistance (1 player) and
    Fine Clothes of Mending (3 copies) don't wait for the friend's answer any more: they keep their own rows (step 10).

### 3. SQLite backups (branch off `main`)

- **Fix the Firebase backups.** They stopped after 2026-05-28 because pCloud's API no longer accepts email and
  password, which `upload_all_data` logs in with (`PyCloud(PCLOUD_USER, PCLOUD_PASS, …)`). The fix, checked on
  2026-11-17:
  - Log in with an OAuth2 token instead: `PyCloud('', os.getenv('PCLOUD_ACCESS_TOKEN'), endpoint='eapi',
    oauth2=True)`. The `pcloud` library (2.0.1, released 2025-11-03) sends it as `access_token`.
  - The user made the token with a pCloud OAuth2 app and put it in `.env` as `PCLOUD_ACCESS_TOKEN`. It can read
    `/DnD/common_dnd/development/bot_firebase_backup`, which holds 660 files, the newest from 2026-05-28. pCloud's
    docs give it no expiry. No upload has been tried yet.
  - The user sets it as a Fly secret on prod, and on test for the "Done when" run. `PCLOUD_USER` and `PCLOUD_PASS`
    then go from `.env`, the Fly secrets and CLAUDE.md.
  - The loop's `except Exception` prints only "pCloud backup failed.". Log the exception itself, so a failure shows
    in `flyctl logs`.
  - The loop runs only in prod (`should_enable_backup`). For the test run, upload test's files to a folder of their
    own, not next to prod's dumps.
- Back up the SQLite file in the same backup loop:
  - Take a consistent copy with `sqlite3`'s `Connection.backup` or `VACUUM INTO`. Never copy the file of a live
    database directly.
  - Upload it next to the Firebase dump, with the same timestamp, so the two can be restored together.
  - Don't hold a `session_scope` open during the upload.
- Add an on-demand download like `GET /download_all_data`, behind the same BACKUP_PASSWORD check.

**Done when:** on the test app (deploy with `CURRENT_ENV = TEST`), one backup run produces both files, and the SQLite
copy opens and contains the rules. Update the backup parts of CLAUDE.md and README.

Outcome: done 2026-11-17 on `sqlite_backups`, off `main`. Merged into `main` 2026-12-23 (PR #33).
- Login with `PCLOUD_ACCESS_TOKEN` (OAuth2, `eapi`). The pcloud library returns pCloud's errors as `result` codes
  instead of raising, so every answer is checked, and each upload's stored size too. Failures are logged with their
  traceback, with the token masked (the library puts it in GET URLs).
- Each run uploads `<ts>_firebase_backup_all_data.json` and `<ts>_sqlite_backup_commondnd.db`. The SQLite copy comes
  from the backup API on the single pooled connection (`database.backup_bytes`), switched to rollback-journal mode and
  quick-checked. It's taken after the Firebase read, so every row Firebase references is in it.
- Prod uploads to its old folder; test and dev to the same path plus `_test` or `_dev`.
- New, behind `BACKUP_PASSWORD`: `GET /download_sqlite_backup`, and `POST /upload_backup`, which runs one backup now in
  any environment and leaves `last_backup` alone. The daily loop stays prod-only.
- The daily backups had stopped after 2026-05-08 (prod's `last_backup`), not 2026-05-28. The 05-28 file was most
  likely a manual dump.
- Verified on prod, not test: the deploy of 2026-11-17 (v90) uploaded both files at startup. The SQLite copy passed
  quick_check and holds all 36 rules. pCloud has both files for every day from then through 2026-12-22.
- v89, 34 minutes before v90, had gone to prod by accident with `CURRENT_ENV = TEST`. The next Firebase dump was
  byte-identical to the 2026-11-16 one, so nothing was written in that window.
- Restoring a SQLite backup isn't built. Steps 12 and 13 need a tested procedure first.

### 4. Alembic (branch off `main`)

- Add Alembic with a baseline revision that matches the current `db/tables.py` (`node`, `rule`). The existing
  databases (dev, test, prod) were made by `create_all`: stamp them with the baseline instead of re-creating them.
- Run `upgrade head` from `database.init_database()` at startup. Fly's `release_command` runs in a temporary machine
  without the volume, so it can't run migrations.
- Keep the naming convention in `db/tables.py`: Alembic's batch mode on SQLite needs named constraints.

**Done when:** a fresh dev database is built from the migrations alone, upgrading a copy of the test database changes
nothing, and the "create_all only adds missing tables … no Alembic yet" part of CLAUDE.md is rewritten.

Outcome: done 2026-11-17 on `alembic`, off `main`.
- Alembic 1.20.1 with SQLAlchemy 2.1.9. The baseline `ae9ab685406f` builds `node` and `rule` byte-identical to create_all.
  `database.init_database()` stamps or upgrades at every startup, in one transaction.
- A database that create_all made is stamped only if its schema is exactly the baseline's, and otherwise the startup
  stops with the file untouched. Dev was stamped on 2026-11-17. A snapshot of test's database taken that day (5 nodes,
  5 rules, id counter 7) upgraded with no change but `alembic_version`. Its data was all in the uncheckpointed `-wal`
  file, so only the backup API gives a usable copy (step 3).
- Before prod's first deploy of this, run `tools/check_migrations.py --upgrade-copy` on a snapshot of prod's database,
  so a mismatch can't stop prod's startup.
- Step 8: add `item` to `tables.py`, then follow "A new revision" in CLAUDE.md. Autogenerate sorts CHECK constraints by
  name and the check compares SQL text, so list them in `tables.py`'s order. `alembic` was merged into `main` (PR #31)
  and `new_item_data` rebased onto it on 2026-11-17.
- Migrations run with foreign keys off. A rebuild of an AUTOINCREMENT table needs
  `table_kwargs={'sqlite_autoincrement': True}`, or the run is rolled back.
- Steps 12 and 13: an image without the database's revision won't start ("Can't locate revision"). Once step 8's
  revision has run, rolling back to an older image first needs the SQLite backup restored (step 3) or an
  `alembic downgrade` run with the new image. Step 13's Rollback does the downgrade.

### 5. Prod runs on its SQLite volume (you + Claude)

As of 2026-10-02 (see the fly-setup memory), prod had its volume and staged secrets, but hadn't yet been deployed with
`[mounts]`. Check with `~/.fly/bin/flyctl volumes list -a common-dnd-backend` and the current release, and deploy if
needed.

**Done when:** the prod machine mounts `/data` and serves the rules API.

Outcome: already done when checked on 2026-11-17.
- Prod mounts its volume (`commondnd_data`) at `/data`, and its database holds 36 rules created on 2026-10-23.
  Release v88 of 2026-10-02 probably brought the mount.
- Step 3's deploy (v89) stamped that `create_all` database with the baseline revision `ae9ab685406f`, without a
  `--upgrade-copy` check first. The stamp's own exact-schema check passed.

### 6. DEV gets its own Firebase prefix (branch off `main`; only if Q5 is `/dev`)

- In `EnvironmentConfig`, replace the `should_use_test_data_sources` flag with a prefix per environment: `/dev`,
  `/test`, or the root. Every `init_*_source` uses it. `itemssource` keeps reading `all_items2` from the root until
  step 8 replaces it.
- Seed `/dev` once by copying `/test`. This writes to Firebase, so it needs the user's OK.

**Done when:** a local run reads and writes only under `/dev`, and test and prod are unchanged. Update "Environment
switching" in CLAUDE.md.

Outcome: done 2026-12-23 on `dev_firebase_prefix`, off `main`, and merged the same day (PR #34). `new_item_data` was
rebased onto it.
- `EnvironmentConfig.get_firebase_prefix()` returns `/dev`, `/test` or `""` (prod), and replaces
  `should_use_test_data_sources`. Every `init_*_source` takes that `prefix`, except `itemssource.init_items_source()`,
  which takes nothing: `all_items2` stays at the root in every environment.
- TEST and PROD ask for exactly the same paths as before. In a local run, everything was read and written under
  `/dev`, except `all_items2`, which was only read.
- `/dev` was seeded once from `/test`: 12 nodes, 156 KB. Left out: `authorization` (saved logins, so sign in again
  locally), `last_backup`, and four nodes no code reads (`all_items`, `all_items2`, `backend`, `test_grouped_posts`).
- Firebase's rules have `"dev": {"players": {".indexOn": ["player_status"]}}` next to `"test"` since 2026-12-23 (edited
  in the console, not in the repo). `GET /get_active_players` needs it. Any new `order_by_child` query needs an index
  under each of the three prefixes.
- For steps 9 to 11: full dumps now have a `dev` key next to `test`. `tools/check_items_json.py --env` knows only
  `prod` and `test`.

### 7. Maintenance mode (branch off `main`)

- Add a `before_request` hook in `request/flaskbase.py`. While the environment variable `MAINTENANCE_MODE` is `1`,
  every request gets a JSON 503, "Down for maintenance", except `GET /`, to see that the app is alive, and
  `GET /download_all_data` and `GET /download_sqlite_backup`, because step 13 takes its backups during maintenance.
  Refuse websocket connections too.
- You turn it on and off with `fly secrets set` or `fly secrets unset MAINTENANCE_MODE -a <app>`. Either one restarts
  the machine.

**Done when:** it works on the test app, and README and CLAUDE.md mention it.

Outcome: done 2026-12-23 on `maintenance_mode`, off `main`, and merged the same day (PR #35). `new_item_data` was rebased
onto it.
- `EnvironmentConfig.is_maintenance_mode()` reads the variable at startup. `MAINTENANCE_ENDPOINTS` in
  `request/flaskbase.py` lists what still answers: `GET /`, `GET /download_all_data` and `GET /download_sqlite_backup`.
- Refused requests reach neither Flask-Limiter (so not Discord), Firebase nor SQLite. The 503 has the CORS headers.
- Socket.IO is refused with the same 503, so open pages and a running bot reconnect by themselves afterwards. The bot
  can't be started during maintenance: it connects once at startup and fails.
- It stops requests only: the startup still migrates the database, and prod's backup loop still runs.
- The limiter's key function no longer sends `BACKUP_PASSWORD` to Discord, so the backup endpoints also work when
  Discord is down (`requestutils.check_backup_password`).
- It was turned on and off on the test app. Downloading a backup with the password during maintenance was only confirmed
  in local runs: try it in step 12.
- For step 13: an image from before this step ignores `MAINTENANCE_MODE`, so a rollback to one opens the app at once.
  Unset the secret after a rollback.

### 8. `item` table, SQL catalog, importer, shop rules (`new_item_data`)

- **The `item` table**, added as an Alembic revision:

  | Column | Definition |
  |---|---|
  | `id` | integer with `sqlite_autoincrement`, so ids are never reused |
  | `name` | unique ignoring capitalization: `COLLATE NOCASE` plus a named unique index, and a check that it isn't blank |
  | `description`, `price` | text |
  | `rarity` | stored lowercase, not blank |
  | `rarity_level` | `minor`, `major` or null; an empty string is stored as null |
  | `attunement`, `consumable`, `official`, `banned`, `always_available` | booleans, not null |
  | `variants` | a JSON list, or null |
  | `in_catalog` | boolean |
  | `origin` | `catalog`, `player_copy` or `dummy` |
  | `created_at`, `updated_at` | epoch milliseconds, as in `node` |

  A named check enforces Q8 and Q13: a row that isn't banned has one of the 5 rarities and a `rarity_level`. Banned
  rows may have any rarity, `artifact` among them, and a null `rarity_level`. A second one enforces Q12: a common
  that isn't banned is `always_available`. Artifacts have no price and none is planned (Q13), so they stay banned
  by this check.
- Never delete a row that anything may reference. Removing an item from the catalog sets `in_catalog = false`.
- **Reading (Q11):**
  - A new SQL source, `source/itemtablesource.py`, replaces the Firebase reads in `source/itemssource.py`. The name
    is deliberately not `itemsource.py`, one letter away from the old file. Its list
    function takes keyword filters:
    `get_items(*, banned=None, always_available=None, rarity=None, rarity_level=None, attunement=None,
    consumable=None, official=None, in_catalog=True, ids=None)`.
    - `None` means "any". `rarity` and `rarity_level` take one value or a collection, and match ignoring
      capitalization.
    - It runs one SQL query and sorts by name. Each row comes back as a dict with today's fields plus `id`. A null
      `rarity_level` comes back as `""`, so clients get the same shape.
    - Next to it: `get_item_by_name(name)`, ignoring capitalization. Step 9 uses `ids`.
  - `provider/itemsprovider.py` holds the shop rules (Q10), in one place, as thin wrappers:
    - `get_static_shop_items()`: `get_items(banned=False, always_available=True)`
    - `get_random_shop_pool(rarities)`: `get_items(banned=False, always_available=False, rarity=rarities)`. The
      shop asks for uncommon to legendary only; the Q12 check already keeps commons out of the pool.
  - Only rows the code can price become `Item` objects. The table check guarantees that for every row that isn't
    banned, so the shop lists only ever hold such rows.
  - The in-memory caches can go, and `/invalidate_items_cache` with them. Neither the bot nor the website has ever
    called it (searched on 2026-12-23, history included).
- **The shops:**
  - `/static_shop_items`, `/buy_static_shop_item` and `/get_all_static_shop_items` use `get_static_shop_items`.
    `/buy_static_shop_item` answers 404 for a name that isn't in it (today it crashes).
  - `magicshop.generate_random_shop_list` gets its pool from `get_random_shop_pool`. It no longer checks `banned` or
    `always_available`, and its `+4` regex goes: the catalog bans those items instead. v2 does, and `--legacy-shops`
    does it for today's catalog.
  - Each character still gets one item of their tier, and the slots left over are filled up to the highest tier, all
    uncommon to legendary, as today. No slot ever holds a common (Q12).
  - `magicshop.sell_item` keeps its `banned` check, because `/set_in_magic_shop` lets the bot set any entries.
- **The item endpoints:**
  - `GET /get_all_items` takes the same filters as optional query parameters, for example
    `?banned=false&rarity=rare,very rare`. With none, it returns every catalog item, as today. Unknown parameters or
    values get a 400.
  - Remove `/get_all_minor_items` and `/get_all_major_items` (Q1), and the code only they use:
    `itemsprovider.get_all_minor_items`, `get_minor_item_by_name` and `get_all_major_items`.
  - Every list returns rows with `in_catalog` set, in today's shape plus `id`.
- **The importer**, `tools/import_items.py <catalog.json> [--legacy-shops] [--apply]`:
  - It dry-runs unless given `--apply`.
  - It lowercases `rarity` and `rarity_level`, and stores an empty `rarity_level` as null.
  - It refuses a file with rows that break the table check, and lists all of them. Nothing is written.
  - It matches items by name, ignoring capitalization: it updates the ones that exist and creates the rest, setting
    `in_catalog = true` and `origin = 'catalog'`.
  - Catalog rows missing from the JSON get `in_catalog = false`.
  - `--legacy-shops` (Q14) keeps today's shops when the source is today's `all_items2`: it sets `always_available`
    on every minor item and every common (Q12), and `banned` on every item whose name matches `+4`.
  - It prints what was created, what was updated (with the fields that changed) and what was retired.
  - It accepts every shape the checker accepts: reuse the checker's loader.
  - It works on `EnvironmentConfig.get_database_path()`, so on Fly it runs on the machine.
- **Update `tools/check_items_json.py`:**
  - Its dry run runs the Firebase code paths through a fake `items_ref_2`, with stand-ins for this step's filters
    since 2026-11-16. Point it at a scratch SQLite database built by the importer instead, so it uses the real
    `get_items` and shop wrappers.
  - Make it accept `--old sqlite:<path>`.
  - Move `FakeRef` into a shared helper, for step 9's tests. `FakeQuery` goes: only the Firebase item lists needed it.

**Done when:**
- importing the October export with `--legacy-shops` into a scratch database, then running the checker against it
  with the October export as OLD, shows no item moving between the shops, apart from banned items leaving the static
  shop and the major commons that no shop sells today joining it
- tests pass for:
  - `get_items` with each filter and with combinations
  - the pool `generate_random_shop_list` receives holds no banned and no `always_available` item
  - each character's item is of their tier, and no slot, filler included, ever holds a common
  - the static shop holds exactly the rows that are `always_available` and not banned
  - the table refusing a row that isn't banned but has a rarity outside the 5, no `rarity_level`, or `artifact`, or
    is a common without `always_available`
- route tests for the item endpoints pass, `/get_all_items` filters included: Flask test client, with stubs as
  described in the python-environment memory
- README describes the shop rules and the filters, and no longer lists the removed endpoints

Outcome: done 2026-12-23 on `new_item_data`.
- Revision `b08bca9f38c2` adds `item`. On a copy of prod's 2026-12-22 database it changes nothing else.
- The October export with `--legacy-shops`, checked against itself: static shop 188 -> 231 (the 43 major commons),
  random shop 632 -> 632, no other moves.
- v3: the importer refuses 17 items (14 with text in `attunement`, 3 rarities). With those fixed, a dry run over
  the October catalog creates 1,579, updates 273 and retires 36.
- The loader is in `tools/import_items.py`, and also reads `firebase` and `sqlite:<path>`. Step 14 also removes its
  5etools conversion and `--legacy-shops`.
- `/get_all_items` has no `ids` or `in_catalog` parameter. Rarities are now always lowercase in responses.
- Steps 9 and 10: the table checks also apply to rows with `in_catalog = false`. A common they create must be
  `always_available`, and an item without a price must be `banned`. In the 2026-12-22 dump, 3 of the 88 owned
  copies that v3 lacks are commons without `always_available`; none lacks a price.
- Names match ignoring capitalization for A to Z only in SQL; the importer also handles accented letters.
- Step 9's tests: `FakeRef` in `tools/scratch.py` has only `get` and `set`. It still needs `child`, `update` and
  `order_by_key().equal_to()`, which `source/playerssource.py` reads a player and an inventory with.

### 9. Inventories, reserved items and the magic shop as references (`new_item_data`)

- **The format of a Firebase entry:**

  | Where | Entry |
  |---|---|
  | inventories | `{item_id, quantity, index, sellable, variant, current_holder, rarity, rarity_level}`, where `rarity` and `rarity_level` are what the copy was bought at (Q3) |
  | reserved items | `{item_id}` |
  | magic shop | `{item_id, index, quantity, sold, sellable}` |

- **Reading:**
  - Fill in the item data from SQLite in `source/playerssource.assemble_player` and in the magic shop read, with one
    SQL query per call.
  - Close the SQL session before any Firebase I/O.
  - A filled-in entry looks exactly like today's, plus `item_id`, so the endpoints and
    `charactersprovider.map_player_object` stay as they are. Its `rarity` and `rarity_level` are the entry's own, not
    the row's (Q3), so a banned row with a rarity the code can't price still gives a usable copy.
  - Entries in the old format (no `item_id`) pass through unchanged (Q7).
  - An id that doesn't exist yields a placeholder item ("Unknown item #id") and a log line, never a crash.
- **Writing:**
  - `Item`, `InventoryItem` and `ShopItem` carry `item_id`.
  - `charactersprovider.add_or_update_players` and `magicshopprovider.set_in_magic_shop` write references.
  - An old-format entry that is still in a player's list when the list is written back is converted on the spot. It's
    matched to a row by name, or a new row is made with `in_catalog = false` and `origin = 'player_copy'`.
- **Purchases:**
  - Items in both shops carry their id.
  - A purchase stores the rarity and `rarity_level` it was paid at.
  - Copies stack by `item_id` + sellable + variant + rarity + `rarity_level`.
  - `add_dummy_item_to_inventory` matches or creates its row by name, with `origin = 'dummy'` and
    `in_catalog = false`.
  - `/set_in_magic_shop` accepts entries with `item_id`, and resolves old-style objects by name.
- **Refunds:** from the entry's own rarity and `rarity_level` (Q3), as today.
- Before calling the step done, check `source/logssource.py`, and the rest of the code, for other item copies.

**Done when:**
- Tests with the Firebase fake and a scratch database cover:
  - buying from both shops, stacking, selling and refunding, deleting
  - setting the holder, adding a dummy item, reserving, generating a magic shop
  - reading the old and the new format, and an id that doesn't exist
- Q1 found no other code reading those Firebase paths, so no other client changes.

Outcome: done 2026-12-23 on `new_item_data`.
- Reserved items and magic shop entries also store `rarity` and `rarity_level`, unlike the table above: a banned row may
  have no price, and then its player or the whole shop couldn't be loaded.
- `itemtablesource.fill_in_items` and `to_item_references` do the reading and writing for `playerssource` and
  `magicshopsource`. That covers `/update_in_players` too, through which the bot sends back whole players without
  `item_id`.
- Step 10 can reuse `to_item_references` and `get_or_create_item_ids`. The first gives every new row the origin
  `player_copy`, so step 10 has to recognize the dummy items itself, by their description.
- On prod's 2026-12-22 dump with the accepted catalog and no merge map: 68 rows made, and every entry kept its own
  fields.
- Steps 12 and 13: don't restore an older SQLite backup alone. Newer ids would point nowhere, and later be handed out
  again to other items. Restore the Firebase paths from the dump with the same timestamp.
- An id without a row reads as "Unknown item #id". If the bot writes that player back, it becomes a row with that name.
- The bot's `sell_item_general` still skips names with "potion", "scroll" or "ammunition".

### 10. Migration script (`new_item_data`)

`tools/migrate_items_to_sql.py --env <dev|test|prod> (--dump <file> | --live) [--merge-map <file>] [--apply]`

- **Dry run (the default):** it builds the result in a scratch copy of the SQLite database and writes the Firebase
  update it would send to a JSON file. It changes nothing.
- **Order:**
  1. If `item` is empty, import the catalog: the accepted JSON, or `all_items2` with `--legacy-shops` (Q14).
  2. For every inventory entry, reserved item and magic shop entry, find its row. Match by name ignoring
     capitalization, then through the merge map. If nothing matches, create a row with `in_catalog = false` and
     `origin` set to `player_copy` or `dummy`.
     - Each entry keeps its own rarity and `rarity_level` (Q3), so a row the code can't price is still a match. An
       example is Master's Amulet in v2: banned, with rarity `unknown (magic)`. If Q3 goes the other way, such a row
       can't be matched, and step 11 settles the entry through the merge map or a fix to the catalog.
     - The merge map is a JSON list of `{"from": <owned name>, "to": <catalog name>, "variant": <variant or null>,
       "note": …}`. A `variant` target sets the entry's `variant`, for example `Greatsword +1` becomes `+1 Weapon`
       with variant `+1 Greatsword`. An entry with `"to": null` keeps its own row.
     - A draft made from the 2026-11-16 dump against v2 is
       `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/2026-11-16_merge_map_draft.json`. It has 66
       entries: 59 mapped by Claude, 4 asked of the friend, and 3 test or homebrew items that keep their own rows.
  3. Commit SQL.
  4. Send one Firebase multi-path `update` that rewrites every changed path (`player_inventories/<id>`,
     `players/<id>/reserved_items`, `magic_shop_items`). Firebase then changes all at once or not at all.
- **Rerunnable:** entries that already have an `item_id` are skipped. After a failed Firebase write, a rerun reuses
  the rows it already made.
- **Report:**
  - rows created, per origin
  - names merged because of capitalization or the merge map
  - copies that differ from their row, field by field. Rarity differences stay on the entries (Q3).
  - names it couldn't resolve, and copies whose row can't be priced
- **Verify:** this is built in, and runs after `--apply` and in dry runs. Re-read every player through step 9's code
  and compare with the dump. Entries, quantities, indexes, sellable, holder, rarity and `rarity_level` must all
  match. Names and variants may differ only as the merge map says, and the other item fields only as Q3 says.

**Done when:** a dry run on the 2026-11-16 dump verifies clean.

Outcome: done 2026-12-30 on `new_item_data`.
- Dry runs with the accepted catalog verify clean on the 2026-11-16 data (1,059 entries; read from the 2026-11-17 backup,
  which is identical) and on the 2026-12-29 dump (1,068 entries). `--apply` has run only in tests, against an in-memory
  Firebase.
- Unlike the plan above:
  - `--catalog <file>` imports a catalog into a dry run's scratch database. Before `--apply`, `tools/import_items.py` does
    that.
  - `--apply` needs `--live`, maintenance mode, and `--env` to be `CURRENT_ENV`: item ids belong to one environment's
    database.
  - The update is verified on a copy in memory before it's sent, and on the live data after.
  - The merge map wins over rows outside the catalog, so that a row made earlier for `Dagger +1` doesn't hide its
    `+1 Weapon`. It may be a list, or an object with the list as `entries`, like the draft.
- **Decided by the user, 2026-12-30:** an owned item that may not be the friend's item keeps its name and gets its own row
  outside the catalog, because it may be a custom item. Its description, rarity and refund stay as they are, and no shop
  sells it. These five get `"to": null`: Fine Clothes of Mending (3 copies) and Armor of Necrotic Resistance, which were
  questions for the friend, and Barrier Tattoo, Unarmed Wraps +2 and Wraps of Unarmed Power +3, which the draft matched
  only by their rarity.
- Step 11: the draft merge map needs those five and the changes below for v4. With them, a dry run on the 2026-12-29 dump
  verifies clean and renames 60 names. The rows outside the catalog are those five, Simulacrum Reward, TestItem1 and
  TestItem2.

  | From | To | Variant |
  |---|---|---|
  | Admantine Plate | Adamantine Armor | Adamantine Plate Armor |
  | Crystal Blade (Rapier) | Crystal Blade | Crystal Rapier |
  | Weapon of Warning (Dagger) | Weapon of Warning | Dagger of Warning |
  | Rapier of Wounding (new) | Sword of Wounding | Rapier of Wounding |
  | Scimitar +1 (new) | +1 Weapon | +1 Scimitar |
  | Stirring Dragon's Wrath Hand Crossbow (new) | Stirring Dragon's Wrath Weapon | Stirring Dragon's Wrath Hand Crossbow |
- Step 13: the website shows a copy's variant instead of its name, but the bot's inventory list in Discord prints only
  the name (`get_inventory_item_row_string` in the bot's `util/itemutils.py`). `Greatsword +1` would read `+1 Weapon`
  there, so the bot should show the variant before the cutover.
- Step 12:
  - Check that `fly ssh console` sees `MAINTENANCE_MODE`, or `--apply` refuses to run.
  - Try step 13's rollback, with the script's `--restore`.
- **The restore**, added 2026-12-30: `--restore <dump>` puts the inventories, reserved items and magic shop back exactly
  as they are in the dump from before the migration, for step 13's rollback. In memory, with the 2026-12-29 dump and
  step 11's files, migrating and then restoring gives back exactly the original data (60 lists).
  - It needs only the dump. The item table and the merge map are for its report, which lists per player what changed
    since the dump. Without the merge map, the 60 renamed names show up there as changes.
  - It refuses a dump that holds references. The new code writes some whenever it runs outside maintenance mode, so the
    dump has to be from before that.

### 11. Dry run on a fresh prod dump

- Get a fresh dump (`GET /download_all_data`) and run step 10's dry run with `--env prod`.
- Go through the report with the user:
  - the merge map: start from step 10's draft with the changes in its Outcome, and add the names the fresh dump brings
  - dummy items worth keeping
  - copies whose rarity differs from their row
- Save the merge map next to the catalog JSON and record its path under "Outcome".

**Done when:** the user accepts the report.

Outcome: done 2026-12-30 on `new_item_data`, accepted by the user.
- **The files**, in `~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2/`:
  - the merge map: `2026-12-30_merge_map.json`, 69 entries, sha256
    `dc1ab17adaa2b8a21bb411913274f9f103145555f46e251a002b501a21ffb883`. The report is next to it (`….report.txt`).
  - the catalog: `2026-12-30_items_2026_v4_fixed.json`, 2,437 items, sha256
    `39fb80b51f1f9288c079583967fc23a97d273e31ee9e38d7678604718c64fdb8`. The checker finds 0 errors and 10 warnings.
- **The run:** on a dump downloaded from prod on 2026-12-30 at 16:09 UTC. All 1,068 entries read back right. 60 names go
  through the merge map, and 5 change only in capitalization. The dump brought no new names.
- **Decided by the user:** the one owned Elemental Gem gets its own row. The catalog's `Elemental Gem` was a banned group
  entry, whose text ("Multiple variations of this item exist…") would have replaced the copy's description. Names are
  unique, so the group entry left the catalog. The four specific gems stay. If a later catalog has a plain
  `Elemental Gem` again, its import overwrites the player's description.
- **Outside the catalog** are 9 rows, which no shop sells and `/get_all_items` doesn't list: Elemental Gem, the five of
  step 10, and Simulacrum Reward, TestItem1 and TestItem2, which the user keeps.
- **Rarity:** 18 entries of 10 items differ from their row and keep their own. 8 of those copies sell back for 4 uncommon
  tokens while the item now costs 3, so each can gain its player 1 token, once.
- **For step 13:** a magic shop that the old code generated can hold items the new catalog bans: 58 of the 632 it draws
  from, and 2 of the 20 in this dump (Helm of the Scavenger, Bobbing Lily Pad). Nobody can buy those after the cutover.
  Items that moved to the static shop can be in it too, at another price.

### 12. Rehearsal on the test app (you + Claude)

1. Deploy `new_item_data` to test with `MAINTENANCE_MODE=1`. With the user's OK, first copy prod's paths that hold
   items into `/test`, for realistic data.
2. Upload the catalog JSON and the merge map (step 11's Outcome names both) to `/data` on the machine
   (`fly ssh sftp shell`).
3. Take a Firebase dump, which the rollback restores from. Then run the importer and the migration with `--apply`, through
   `fly ssh console`.
4. Unset maintenance mode. In the website and the bot, try:
   - viewing inventories, buying from both shops, selling, deleting
   - setting a holder, adding a dummy item, reserving, generating a new magic shop
   - the random shop on the website: buying an item with variants, which 55 of its items have now, and buying from a page
     that was loaded before a new shop was generated, which must sell nothing (409)
5. From what worked, write step 13's exact list of commands, with timings.

**Done when:** everything works, and the rollback below has been tried once.

Outcome: done 2026-12-31 with the code of `f4e7bd8`. The cutover ran twice, with the whole rollback in between. Test is
on the new version, with maintenance mode off. No code had to change.
- **Data:** prod's `players`, `player_characters`, `player_inventories`, `magic_shop_items` and `magic_shop_last_date`
  from the 2026-12-30 16:15 UTC dump replaced test's. 27 Active players without a message on the test server became
  Inactive, and the ids of the prod bot's messages were left out.
- **Migration:** 1,068 entries in 60 lists the first time, 1,070 the second. The report was the same as step 11's, with
  the same 9 rows outside the catalog. Every entry read back right, and a comparison of the dumps from before and after
  agreed.
- **Tried, and right in Firebase:**
  - website: inventories, both shops, a purchase that stacks on a migrated copy, an item with variants, a consumable,
    selling, deleting and setting a holder. A page loaded before the new shop sold nothing (409).
  - bot: its inventory message shows the variants, and the backend finds every item again when the bot writes a player
    back without `item_id`. Also buying, selling, dummy items, reserving, buying the reserved item, and the new shop it
    posts at startup.
  - a copy refunds at the rarity it was bought at: Mithral Armor, bought as minor, gave 1 token back, not 4.
- **Rollback:** the restore's report listed exactly what had changed. All 60 lists were equal to the dump afterwards,
  and the database was the same as before the rehearsal, rules included. The old version showed the old inventories and
  sold from both shops.
- **An open ssh session doesn't keep the machine running.** Fly stopped it 5 min 44 s after its start, in the middle of
  a command. With a request to `GET /` every 45 seconds it was never stopped, but the website and the bot were connected
  for part of that time too. Step 13 has the loop.
- **Memory:** the scripts need at most 100 MB, and at least 213 MB stayed available. Nothing was killed.
- `flyctl ssh console` sees `MAINTENANCE_MODE` and starts in `/app`. Both backup downloads work during maintenance.
- The bot can keep running: it reconnected by itself after every maintenance.
- The Dockerfile pins no versions, so prod's image can get newer packages than the rehearsed one, which has
  Flask-SocketIO 5.7.3 and SQLAlchemy 2.1.10. Decided by the user, 2026-12-31: they stay unpinned.
- Found, but not part of this plan: when the bot writes a player back, the player's `last_played` is lost, because the
  bot doesn't know the field. `/get_inactive_players` then lists them. `main` does the same.

### 13. Prod cutover (you + Claude)

You run every command that touches prod. The times are from the second run of step 12. From the start of the deploy to
maintenance off it took just under 3 minutes, with the catalog and the merge map already uploaded. Allow 15 minutes, to
read the reports.

**Before the day:**
- The running bot has to show variants (`common-dungeon-bot` PR #58), or `Greatsword +1` reads `+1 Weapon` in Discord.
- Announce the downtime.
- An upgrade of a copy of prod's 2026-12-30 SQLite backup adds only the `item` table and keeps all 36 rules.

**The commands**, from the repo root, on `new_item_data` with a clean tree:

1. Prepare the shell, and write down the image that prod runs now. The rollback redeploys it. Expect v92, unless
   something was deployed since 2026-12-30.

   ```
   A=common-dnd-backend; F=~/.fly/bin/flyctl; U=https://common-dnd-backend.fly.dev
   ITEMS=~/pCloudDrive/DnD/common_dnd/development/items_catalog_v2
   OUT=~/common-dnd-cutover; mkdir -p -m 700 $OUT
   sha256sum $ITEMS/2026-12-30_items_2026_v4_fixed.json $ITEMS/2026-12-30_merge_map.json   # as in step 11's Outcome
   $F releases --image -a $A | head -4
   $F secrets list -a $A
   ```

2. Upload the files (about 7 s). This can be done before the downtime.

   ```
   $F ssh sftp put -a $A $ITEMS/2026-12-30_items_2026_v4_fixed.json /data/2026-12-30_items_2026_v4_fixed.json
   $F ssh sftp put -a $A $ITEMS/2026-12-30_merge_map.json /data/2026-12-30_merge_map.json
   ```

3. Set `CURRENT_ENV = Environment.PROD` in `config/environment.py`, and switch `fly.toml` to the prod block. Check both
   with `git diff`, then deploy (55 to 100 s, mostly the build, while the old version still answers). Then undo both
   changes.

   ```
   $F secrets set --stage MAINTENANCE_MODE=1 -a $A
   $F deploy -a $A -y --ha=false
   git restore config/environment.py fly.toml
   curl -s $U/static_shop_items   # {"message":"Down for maintenance"}
   ```

4. Keep the machine running, in a second terminal, until maintenance mode is off:

   ```
   while true; do curl -s -o /dev/null -w '%{http_code} ' https://common-dnd-backend.fly.dev/; sleep 45; done
   ```

5. Download the Firebase dump and a SQLite backup, and upload the dump (1 to 6 s, then 4 to 8 s). The rollback restores
   from this dump, so it has to be from after maintenance mode went on and before the migration.

   ```
   backup() { curl -sSf -H @<(sed -n 's/^BACKUP_PASSWORD=/Authorization: Bearer /p' .env | tr -d "\"'") -o $2 $U/$1; }
   backup download_all_data $OUT/before_migration_firebase.json
   backup download_sqlite_backup $OUT/before_migration_sqlite.db
   ls -la $OUT
   $F ssh sftp put -a $A $OUT/before_migration_firebase.json /data/before_migration_firebase.json
   ```

6. Dry runs (5 s and 6 s). Nothing is written yet: the migration imports the catalog into a scratch database only.

   ```
   $F ssh console -a $A -C "python tools/import_items.py /data/2026-12-30_items_2026_v4_fixed.json" \
       | tee $OUT/import_dry_run.txt | grep -E '^(Created|Updated|Retired|Refused|Written|Dry)'
   $F ssh console -a $A -C "python tools/migrate_items_to_sql.py --env prod --live --merge-map /data/2026-12-30_merge_map.json --catalog /data/2026-12-30_items_2026_v4_fixed.json" \
       | tee $OUT/migrate_dry_run.txt
   ```

   - The importer should create 2,437 items, and update, retire and refuse none.
   - "Items made outside the catalog" should list only step 11's 9 rows. Any other name is new since step 11, and may
     belong in the merge map.
   - The verification should list 0 entries.

7. Write it (4 s and 6 s). Go on to the second command only after "Written."

   ```
   $F ssh console -a $A -C "python tools/import_items.py /data/2026-12-30_items_2026_v4_fixed.json --apply" \
       | tee $OUT/import_apply.txt | grep -E '^(Created|Updated|Retired|Refused|Written|Dry)'
   $F ssh console -a $A -C "python tools/migrate_items_to_sql.py --env prod --live --merge-map /data/2026-12-30_merge_map.json --apply" \
       | tee $OUT/migrate_apply.txt
   ```

   It should end with "Verification of the live data: what doesn't read back right (0)". If it lists anything, leave
   maintenance mode on and look into it first.

8. Turn maintenance mode off (about 10 s), and stop the loop of point 4.

   ```
   $F secrets unset MAINTENANCE_MODE -a $A
   ```

9. Right away, have an admin post a new magic shop in the shop channel, because the old one can hold banned items (step
   11): `$shop.generate.4,4,4,4,9,9,9,9,9,9,9,9,14,14,14,14,14,15,15` (the bot's own levels).
10. Smoke-test as in step 12: an inventory, both shops, one purchase. Watch `$F logs -a $A`.
11. Merge `new_item_data` into `main` with a pull request (decided by the user, 2026-12-31: after the cutover, not before).

If the catalog were today's `all_items2` instead, the importer would need `--legacy-shops` (Q14).

**Rollback** (about 4 minutes; tried on test 2026-12-31). It uses the variables of point 1, and `backup` of point 5.

1. Turn maintenance mode on, and start the loop of point 4 again. It matters more here: a machine that stops and starts
   between the downgrade and the redeploy upgrades its database again.

   ```
   $F secrets set MAINTENANCE_MODE=1 -a $A
   ```

2. Restore `player_inventories`, `players/*/reserved_items` and `magic_shop_items` from the dump of the cutover's point
   5, which is on the machine since then. Do a dry run, read its report, and apply it (4 s each):

   ```
   backup download_all_data $OUT/before_restore_firebase.json
   $F ssh console -a $A -C "python tools/migrate_items_to_sql.py --env prod --live --restore /data/before_migration_firebase.json --merge-map /data/2026-12-30_merge_map.json" \
       | tee $OUT/restore_report.txt
   $F ssh console -a $A -C "python tools/migrate_items_to_sql.py --env prod --live --restore /data/before_migration_firebase.json --merge-map /data/2026-12-30_merge_map.json --apply" \
       | tee $OUT/restore_apply.txt
   ```

   - Keep the report. Purchases, sales and other inventory changes since the dump are lost, while the tokens spent or
     refunded stay. It lists per player the entries that disappear, come back or change quantity, for an admin to correct
     by hand after the rollback. A second run no longer shows them.
   - It doesn't show consumables that were bought, changed holders, or tokens. For the tokens, compare `players` in
     `before_migration_firebase.json` and `before_restore_firebase.json`.
   - Do this before the downgrade below, which deletes the item names that the report uses.
   - A player deleted since the dump, or whose id was changed, isn't brought back. The report lists them.
   - `magic_shop_last_date` isn't restored, so the bot posts the next shop at its usual time.
3. Back up the SQLite database, then downgrade it to `ae9ab685406f`, the newest revision the old code has (4 s). Without
   the downgrade, the old code stops at startup with "Can't locate revision identified by 'b08bca9f38c2'". Only the new
   image can run it, so do it before the redeploy:

   ```
   backup download_sqlite_backup $OUT/before_rollback_sqlite.db
   $F ssh console -a $A -C "alembic downgrade ae9ab685406f"
   ```

   The downgrade deletes every `item` row. The rules stay.
4. Redeploy the previous image right away (27 s), with the prod block active in `fly.toml`, because the deploy reads it.
   `CURRENT_ENV` doesn't matter here: it's part of the image.

   ```
   $F deploy -a $A --image <the image of point 1> --rollback -y --ha=false
   git restore fly.toml
   ```

   - If the new image starts again before that, it upgrades the database again, with an empty `item` table, and step 3
     has to be repeated.
   - An image with step 7 (`main` since 2026-12-23) stays in maintenance mode. An older one opens the app at once.
5. Turn maintenance mode off, and stop the loop: `$F secrets unset MAINTENANCE_MODE -a $A`.
6. Have an admin run the bot's `$shop.repost` in the shop channel. The Discord message may list a newer shop than the
   restored one, and the bot buys by index only.

`all_items2` stays untouched until step 14, so the old code has its catalog again after a rollback. The `item` rows are
gone then, except in the backup: the next cutover makes them again with the importer and the migration.

Outcome: done 2026-12-31 with the code of `f4e7bd8`. Prod runs it since v93, and since v94 with maintenance mode off. The
app was in maintenance mode for about 6 minutes, from 12:57 to 13:03 UTC.
- **Import and migration:** 2,437 items created, and 1,068 entries in 60 lists converted. The 9 rows outside the catalog
  are step 11's, and there were no new names. Every entry of the live data read back right. The report differed from
  step 11's only by the magic shop, which had changed since.
- **Smoke test**, by the user: works. A new Mithral Chain Shirt made its own entry next to an older Mithral Armor, as
  intended: the variant and the rarity differ, and the old copy refunds 1 uncommon token, the new one 4.
- **No new magic shop was posted** (decided by the user), so that players could still buy from the old one. Of its 20
  items, Mirror of Reflected Pasts is banned now and can't be bought, and Quaal's Feather Token, Bird became a
  consumable, so a purchase isn't added to the inventory. The bot posts the next shop on Sunday, 2027-01-03.
- **For a rollback:** the image before the cutover is v92's,
  `registry.fly.io/common-dnd-backend:deployment-01MB3SNQB8ETSXT0P76X82JS38`. The dump and the SQLite backup from before
  the migration are in `~/common-dnd-cutover`, and the dump is also `/data/before_migration_firebase.json` on the machine.
- **Still to do:** point 11, the merge into `main`.

### 14. Cleanup (after about 2 weeks without problems)

- Take a final dump.
- Delete the cutover's files from `/data` on both machines, and `~/common-dnd-cutover`. The dumps hold everyone's data.
- Then remove, with the user's OK for the Firebase parts:
  - the code that reads the old inventory format
  - `all_items2`, `all_items` and `test/all_items*` from Firebase
  - the Firebase item code: `init_in_firebase` and `mix_all_items_and_all_items_2` in `source/itemssource.py`, and the
    item helpers that `run_add_fields.py` uses
  - `tools/check_items_json.py`
  - `tools/migrate_items_to_sql.py` and its tests
- Update CLAUDE.md and README, and mark this plan done.

Outcome:
