"""Diff README.md endpoint inventory + bodies + status codes against code.

Exits 0 when README and code agree, 1 when drift detected.

Detects per route:
  - Routes registered in code but missing from README
  - Routes documented in README but absent from code
  - HTTP method mismatches
  - Auth-level mismatches (Admin / Moderator / Regular)
  - Request body JSON keys: missing-in-README / stale-in-README
  - Query parameter keys: missing-in-README / stale-in-README
  - Status codes returned in code but undocumented (and vice versa)

Status codes 401/498/500 are ignored (auth wrappers / framework error handler).

Does NOT detect: response body shape, prose accuracy, header requirements.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUEST_DIR = REPO_ROOT / "request"
README_PATH = REPO_ROOT / "README.md"

AUTH_WRAPPERS = {
    "execute_admin_request": "Admin",
    "execute_moderator_request": "Moderator",
    "execute_regular_request": "Regular",
}

README_AUTH_KNOWN = {"Admin", "Moderator", "Regular"}

IGNORED_STATUS = {401, 498, 500}


@dataclass(frozen=True)
class RouteKey:
    method: str
    path: str

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class RouteInfo:
    auth: str | None = None
    body_keys: set[str] = field(default_factory=set)
    query_keys: set[str] = field(default_factory=set)
    status_codes: set[int] = field(default_factory=set)
    body_documented: bool | None = None  # None = unknown (README only)
    body_skip_compare: bool = False  # True when README body present but not comparable
    sources: list[str] = field(default_factory=list)


def _extract_route_decorator(decorator: ast.expr) -> tuple[str, list[str]] | None:
    if not isinstance(decorator, ast.Call):
        return None
    func = decorator.func
    is_route = (
        isinstance(func, ast.Attribute)
        and func.attr == "route"
        and isinstance(func.value, ast.Name)
        and func.value.id == "app"
    )
    if not is_route:
        return None
    if not decorator.args or not isinstance(decorator.args[0], ast.Constant):
        return None
    path = decorator.args[0].value
    if not isinstance(path, str):
        return None
    methods = ["GET"]
    for kw in decorator.keywords:
        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
            extracted = [
                elt.value.upper()
                for elt in kw.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            if extracted:
                methods = extracted
    return path, methods


def _detect_auth(func_node: ast.FunctionDef) -> str | None:
    for node in ast.walk(func_node):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        name = None
        if isinstance(callee, ast.Attribute):
            name = callee.attr
        elif isinstance(callee, ast.Name):
            name = callee.id
        if name in AUTH_WRAPPERS:
            return AUTH_WRAPPERS[name]
    return None


def _is_request_json(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "json"
        and isinstance(node.value, ast.Name)
        and node.value.id == "request"
    )


def _is_request_get_json_call(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get_json"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "request"
    )


def _is_request_args(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "args"
        and isinstance(node.value, ast.Name)
        and node.value.id == "request"
    )


def _const_str(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _collect_aliased_names(func: ast.FunctionDef) -> tuple[set[str], set[str]]:
    """Return (json_var_names, args_var_names)."""
    json_names: set[str] = set()
    args_names: set[str] = set()
    for node in ast.walk(func):
        if not isinstance(node, ast.Assign):
            continue
        is_json = _is_request_json(node.value) or _is_request_get_json_call(node.value)
        is_args = _is_request_args(node.value)
        if not (is_json or is_args):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                if is_json:
                    json_names.add(target.id)
                if is_args:
                    args_names.add(target.id)
    return json_names, args_names


def _is_jsonify_call(node: ast.expr) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == "jsonify":
        return True
    if isinstance(func, ast.Attribute) and func.attr == "jsonify":
        return True
    return False


def _extract_endpoint_facts(func: ast.FunctionDef) -> tuple[set[str], set[str], set[int], bool]:
    """Return (body_keys, query_keys, status_codes, body_referenced)."""
    json_vars, args_vars = _collect_aliased_names(func)
    body_keys: set[str] = set()
    query_keys: set[str] = set()
    status_codes: set[int] = set()
    body_referenced = False

    def _is_args_recv(recv: ast.expr) -> bool:
        return _is_request_args(recv) or (isinstance(recv, ast.Name) and recv.id in args_vars)

    def _is_json_recv(recv: ast.expr) -> bool:
        return _is_request_json(recv) or (isinstance(recv, ast.Name) and recv.id in json_vars)

    for node in ast.walk(func):
        # Body keys via subscript
        if isinstance(node, ast.Subscript):
            container = node.value
            key = None
            slice_node = node.slice
            if isinstance(slice_node, ast.Constant):
                key = slice_node.value if isinstance(slice_node.value, str) else None
            if _is_json_recv(container):
                body_referenced = True
                if key:
                    body_keys.add(key)
            elif _is_args_recv(container):
                if key:
                    query_keys.add(key)

        # Body keys / query via .get('x') / .getlist('x') call
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("get", "getlist")
        ):
            recv = node.func.value
            arg_key = node.args[0] if node.args else None
            key = _const_str(arg_key) if arg_key else None
            if _is_json_recv(recv):
                body_referenced = True
                if key:
                    body_keys.add(key)
            elif _is_args_recv(recv):
                if key:
                    query_keys.add(key)

        # Membership tests: 'x' in request.json
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            container = node.comparators[0]
            key_const = _const_str(node.left)
            if _is_json_recv(container):
                body_referenced = True
                if key_const:
                    body_keys.add(key_const)
            elif _is_args_recv(container):
                if key_const:
                    query_keys.add(key_const)

        # bare references like `if request.json:` mark body as referenced
        if _is_request_json(node) or _is_request_get_json_call(node):
            body_referenced = True

        # Status codes from `return ..., N` or implicit 200
        if isinstance(node, ast.Return):
            value = node.value
            if value is None:
                pass
            elif isinstance(value, ast.Tuple) and len(value.elts) >= 2:
                second = value.elts[1]
                if isinstance(second, ast.Constant) and isinstance(second.value, int):
                    status_codes.add(second.value)
                else:
                    status_codes.add(200)
            else:
                # Bare `return <expr>` (non-tuple) is implicit 200.
                status_codes.add(200)

    return body_keys, query_keys, status_codes, body_referenced


def parse_code() -> dict[RouteKey, RouteInfo]:
    routes: dict[RouteKey, RouteInfo] = {}
    for path in sorted(REQUEST_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                parsed = _extract_route_decorator(decorator)
                if parsed is None:
                    continue
                route_path, methods = parsed
                auth = _detect_auth(node)
                body_keys, query_keys, status_codes, body_ref = _extract_endpoint_facts(node)
                for method in methods:
                    key = RouteKey(method=method, path=route_path)
                    info = routes.setdefault(key, RouteInfo())
                    info.auth = info.auth or auth
                    info.body_keys |= body_keys
                    info.query_keys |= query_keys
                    info.status_codes |= status_codes
                    info.body_documented = body_ref or bool(body_keys)
                    info.sources.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}")
    return routes


HEADING_RE = re.compile(r"^####\s+`([A-Z]+)\s+(/[^`]*)`\s*$", re.MULTILINE)
AUTH_LINE_RE = re.compile(r"^\s*-\s+\*\*Auth Required\*\*:\s*(.+?)\s*$", re.MULTILINE)
REQUEST_BODY_BLOCK_RE = re.compile(
    r"\*\*Request Body\*\*:\s*\n```json\s*\n(.*?)\n```",
    re.DOTALL,
)
BODY_SAME_AS_RE = re.compile(r"\*\*Request Body\*\*:\s*Same\b", re.IGNORECASE)
QUERY_PARAMS_RE = re.compile(
    r"\*\*Query Parameters\*\*[^\n]*:\s*\n((?:\s*-\s+`[^`]+`[^\n]*\n?)+)",
)
QUERY_PARAM_NAME_RE = re.compile(r"^\s*-\s+`([^`]+)`", re.MULTILINE)
STATUS_CODE_PATTERNS = [
    re.compile(r"\((\d{3})\)"),                # "(200):"
    re.compile(r"^\s*-\s+(\d{3})\s*[-:]", re.MULTILINE),  # "- 417: ..."
    re.compile(r"\*\*Error Response\*\*:\s*(\d{3})"),     # "**Error Response**: 417"
]


_PLACEHOLDER_PATTERNS = [
    (re.compile(r"\{\s*\.\.\.\s*\}"), "null"),
    (re.compile(r"\[\s*\.\.\.\s*\]"), "null"),
    (re.compile(r"(?<![\"\w])\.\.\.(?![\"\w])"), "null"),
    (re.compile(r",(\s*[}\]])"), r"\1"),
]


def _coerce_loose_json(raw: str) -> str:
    out = raw
    for pattern, repl in _PLACEHOLDER_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def _parse_readme_body_keys(section: str) -> tuple[set[str] | None, bool]:
    """Return (keys_or_None, present). None keys = body present but not comparable."""
    if BODY_SAME_AS_RE.search(section):
        return None, True
    match = REQUEST_BODY_BLOCK_RE.search(section)
    if not match:
        return set(), False
    raw = match.group(1).strip()
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        try:
            loaded = json.loads(_coerce_loose_json(raw))
        except json.JSONDecodeError:
            return None, True
    if not isinstance(loaded, dict):
        return None, True
    return set(loaded.keys()), True


def _parse_readme_query_keys(section: str) -> set[str]:
    block_match = QUERY_PARAMS_RE.search(section)
    if not block_match:
        return set()
    return set(QUERY_PARAM_NAME_RE.findall(block_match.group(1)))


def _parse_readme_status_codes(section: str) -> set[int]:
    codes: set[int] = set()
    for pattern in STATUS_CODE_PATTERNS:
        for hit in pattern.findall(section):
            codes.add(int(hit))
    return codes


def parse_readme() -> dict[RouteKey, RouteInfo]:
    text = README_PATH.read_text(encoding="utf-8")
    matches = list(HEADING_RE.finditer(text))
    routes: dict[RouteKey, RouteInfo] = {}
    for idx, match in enumerate(matches):
        method = match.group(1)
        path = match.group(2)
        section_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        section = text[match.end():section_end]
        auth_match = AUTH_LINE_RE.search(section)
        auth_raw = auth_match.group(1).strip() if auth_match else None
        auth = _normalize_readme_auth(auth_raw)
        body_keys, body_present = _parse_readme_body_keys(section)
        query_keys = _parse_readme_query_keys(section)
        status_codes = _parse_readme_status_codes(section)
        line_no = text.count("\n", 0, match.start()) + 1
        key = RouteKey(method=method, path=path)
        info = routes.setdefault(key, RouteInfo(auth=auth))
        if body_keys is None:
            info.body_skip_compare = True
        else:
            info.body_keys |= body_keys
        info.query_keys |= query_keys
        info.status_codes |= status_codes
        info.body_documented = body_present
        info.sources.append(f"README.md:{line_no}")
    return routes


def _normalize_readme_auth(value: str | None) -> str | None:
    if value is None:
        return None
    first = value.split()[0].strip(".,:;").capitalize()
    if first in README_AUTH_KNOWN:
        return first
    return value


def _filter_status(codes: set[int]) -> set[int]:
    return {c for c in codes if c not in IGNORED_STATUS}


def diff(code: dict[RouteKey, RouteInfo], readme: dict[RouteKey, RouteInfo]) -> list[str]:
    problems: list[str] = []

    code_paths = {k.path for k in code}
    readme_paths = {k.path for k in readme}

    missing_in_readme = sorted(code.keys() - readme.keys(), key=str)
    extra_in_readme = sorted(readme.keys() - code.keys(), key=str)

    for key in missing_in_readme:
        if key.path in readme_paths:
            other_methods = sorted(k.method for k in readme if k.path == key.path)
            problems.append(
                f"METHOD MISMATCH    {key}  code vs README has "
                f"{','.join(other_methods)}  [{', '.join(code[key].sources)}]"
            )
        else:
            problems.append(
                f"MISSING IN README  {key}  [{', '.join(code[key].sources)}]"
            )

    for key in extra_in_readme:
        if key.path in code_paths:
            continue
        problems.append(
            f"MISSING IN CODE    {key}  [{', '.join(readme[key].sources)}]"
        )

    for key in sorted(code.keys() & readme.keys(), key=str):
        c = code[key]
        r = readme[key]

        if c.auth and r.auth and r.auth in README_AUTH_KNOWN and c.auth != r.auth:
            problems.append(
                f"AUTH MISMATCH      {key}  code={c.auth} README={r.auth}"
            )

        if not r.body_skip_compare:
            body_extra_in_code = c.body_keys - r.body_keys
            body_stale_in_readme = r.body_keys - c.body_keys
            if body_extra_in_code:
                problems.append(
                    f"BODY UNDOCUMENTED  {key}  code reads {sorted(body_extra_in_code)} not in README"
                )
            if body_stale_in_readme:
                problems.append(
                    f"BODY STALE         {key}  README lists {sorted(body_stale_in_readme)} not in code"
                )

        query_extra_in_code = c.query_keys - r.query_keys
        query_stale_in_readme = r.query_keys - c.query_keys
        if query_extra_in_code:
            problems.append(
                f"QUERY UNDOCUMENTED {key}  code reads {sorted(query_extra_in_code)} not in README"
            )
        if query_stale_in_readme:
            problems.append(
                f"QUERY STALE        {key}  README lists {sorted(query_stale_in_readme)} not in code"
            )

        c_status = _filter_status(c.status_codes)
        r_status = _filter_status(r.status_codes)
        if not r_status:
            # README opted out of documenting codes — only flag non-200 returns.
            status_extra_in_code = c_status - {200}
            status_stale_in_readme: set[int] = set()
        else:
            status_extra_in_code = c_status - r_status
            status_stale_in_readme = r_status - c_status
        if status_extra_in_code:
            problems.append(
                f"STATUS UNDOCUMENTED {key}  code returns {sorted(status_extra_in_code)} not in README"
            )
        if status_stale_in_readme:
            problems.append(
                f"STATUS STALE       {key}  README lists {sorted(status_stale_in_readme)} not returned by code"
            )

    return problems


def main() -> int:
    code = parse_code()
    readme = parse_readme()
    problems = diff(code, readme)
    if not problems:
        print(f"OK  {len(code)} routes in code, {len(readme)} in README, no drift.")
        return 0
    print(f"DRIFT  {len(problems)} issue(s):")
    for line in problems:
        print(f"  {line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())