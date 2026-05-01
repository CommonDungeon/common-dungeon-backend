# Update README endpoint docs

You're auditing `README.md` against the actual Flask routes in `request/*.py` and fixing every drift the audit surfaces.

## Inputs

- Optional argument: a route path or comma-separated list (`/get_player`, `/login,/logout`). If empty, audit every route.

## Step 1: Run the mechanical checker

Run `python tools/check_readme.py`. The output lists drift in these categories:

- `MISSING IN README` — route in code, no `#### \`METHOD /path\`` heading
- `MISSING IN CODE` — README documents a route no `@app.route` exists for
- `METHOD MISMATCH` — README method does not match decorator `methods=[...]`
- `AUTH MISMATCH` — README auth level disagrees with `execute_*_request` wrapper
- `BODY UNDOCUMENTED` / `BODY STALE` — JSON body keys disagree
- `QUERY UNDOCUMENTED` / `QUERY STALE` — query parameter keys disagree
- `STATUS UNDOCUMENTED` / `STATUS STALE` — status codes (excluding 401/498/500) disagree

Filter the list to the requested route(s) if the user passed any.

## Step 2: For each drift line, read the source

Open the file and line listed in `[request/...:N]`. Read the whole handler — the `@app.route`, the inner `*_action` closure, and the `requestutils.execute_*_request` wrapper. Note:

- HTTP method(s) from the decorator (default `GET`)
- Auth wrapper → `Admin` / `Moderator` / `Regular`, or none → describe actual check (e.g. `Yes (Discord token)` for handlers using `extract_token` directly)
- Every `request.json[...]` / `request.json.get(...)` / aliased variants → request body keys
- Every `request.args.get(...)` / `request.args.getlist(...)` / `request.args[...]` → query keys, plus their default values
- Every `return ..., <status>` and bare `return jsonify(...)` (implicit 200) → status codes
- WebSocket emits via `socketio.emit(...)` → note the event name and payload shape
- Any side effects worth a one-liner ("Initialized shop channel", "log_data" returned, "WebSocket Event")

## Step 3: Edit README.md

For each drifted endpoint, edit the `#### \`METHOD /path\`` block in place. Keep the existing style:

- Heading: `#### \`METHOD /path\``
- One-sentence summary
- `- **Auth Required**: <Admin|Moderator|Regular|No|Yes (Discord token)|Optional>`
- `- **Query Parameters**:` bullet list with `- \`name\` (required|optional): description` (default values inline if present)
- `- **Request Body**:` followed by a fenced ` ```json ` block with the actual keys; placeholder `[...]` / `{...}` allowed for nested arrays/objects whose shape lives elsewhere
- `- **Success Response** (200):` followed by example JSON
- `- **Error Response**: <code> - <reason>` or `- **Error Responses**:` bulleted list
- `- **WebSocket Event**: Emits \`event_name\`` if the handler emits one

For brand-new endpoints (`MISSING IN README`), insert the new section under the topical heading that fits (`### Inventory & Items`, `### Player Management`, etc.) and add a `---` separator, matching the surrounding pattern.

For routes the README documents but code no longer exposes (`MISSING IN CODE`), confirm with `git log -p -- request/` that the route was deleted intentionally before removing the section. If unsure, ask the user.

Do **not** invent fields, status codes, or behavior not present in the source. Every claim in the README must be traceable to a line in `request/*.py` (or the controller/provider chain it calls).

## Step 4: Re-run the checker

Run `python tools/check_readme.py` again. If non-zero, repeat steps 2-3 on the remaining drift. Stop only when the checker prints `OK`.

## Step 5: Summarize for the user

Report: total drift fixed, any sections added/removed, any items the user must decide on (e.g. ambiguous "Same as" body references, deleted routes you weren't sure about).
