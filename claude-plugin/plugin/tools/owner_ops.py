"""Address-based edit operations for RPG owner files.

The GM decides what changed and writes the new text. These operations only
place that text at a declared address: a key path in `current_state.yaml`, a
Markdown heading, or a Markdown table row. The GM therefore never has to quote
the old text back, and deleting or replacing a section costs as little as
appending one.

The module is deliberately semantic-free: it never decides what a fact means,
which owner holds it, or whether a change is plausible. It only refuses
ambiguous or impossible addresses, so a mistyped heading fails loudly instead
of writing in the wrong place. The same holds for the `## Now` budget: dated
lines move to `## History` by their day number alone, never by what they say.
What an edit was not asked to change stays as its author wrote it, remarks
included.
"""

from __future__ import annotations

import json
import re
from typing import Any

import plain_yaml


YAML_OPS = frozenset({"set", "list_add", "list_remove", "list_set"})
MARKDOWN_OPS = frozenset(
    {
        "append",
        "replace_section",
        "remove_section",
        "insert_section",
        "update_fields",
        "upsert_row",
        "set_cells",
        "delete_row",
        "replace",
    }
)
MAX_OPS = 64
MAX_OP_TEXT = 60_000

# Fields the RPG writer owns. A typed edit may never touch them; the writer
# also re-checks the persistence block after every candidate is built.
PROTECTED_YAML_KEYS = frozenset({"continuity_revision", "persistence"})
YAML_RESERVED_WORDS = frozenset({"true", "false", "yes", "no", "on", "off", "null", "y", "n"})

HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")
TABLE_SEPARATOR_RE = re.compile(r"^\|?[ \t]*:?-{3,}:?[ \t]*(\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*(revision|next_id:([A-Za-z][A-Za-z0-9_]{0,31}))\s*\}\}")
REVISION_STAMP_RE = re.compile(r"(?m)^(As of revision:[ \t]*)(\d+)([ \t]*)$")
# A key-path segment: a Unicode identifier (`Sabır`), or a quoted key that may
# hold spaces (`"Kılıç Ustalığı"`), as YAML allows.
KEY_SEGMENT_RE = re.compile(r"\"([^\"\r\n]+)\"|'([^'\r\n]+)'|([\w-]+)")
# The key a YAML mapping line declares, quoted or bare, up to its colon.
LINE_KEY_RE = re.compile(
    r"^ *(?P<raw>\"(?P<dq>[^\"\r\n]*)\"|'(?P<sq>[^'\r\n]*)'|(?P<bare>[^\s\"'#:][^:#\r\n]*?))[ \t]*:(?:[ \t]|$)"
)

# Unicode's own line ends, which `splitlines` cuts at and JSON leaves unescaped.
LINE_END_RE = re.compile("[\x85\u2028\u2029]")

# `## Now` budget: a note's present situation, not its diary. Dated entries
# start with a day marker in any pack language or carry "(day N)".
NOW_MAX_CHARS = 800
NOW_MAX_DATED = 3
DAY_WORDS = ("day", "gün", "tag", "día", "dia", "jour")  # en, tr, de, es, fr
_DAY_WORD = "(?:" + "|".join(DAY_WORDS) + ")"
# A day marker is "Day 12", or an ordinal before the day word: "12. gün" (tr),
# "12. Tag" (de), "12'nci gün", "12th day", "12e jour", "12º día". Turkish may
# add a case ending ("12. günde").
_ORDINAL = r"(?:\s*\.|\s*['’]?\s*[ıiuü]?nc[ıiuü]|st|nd|rd|th|e|er|ème|eme|\.?[ºª])"
# A range ("Days 18-23", "18-23. günler") dates its entry by the first day.
_RANGE_END = r"(?:\s*[-–]\s*\d+)?"
_DAY_MARKER = (
    rf"(?:{_DAY_WORD}(?:s|e)?\s+(\d+){_RANGE_END}\b"
    rf"|(\d+){_RANGE_END}{_ORDINAL}\s*{_DAY_WORD}(?:ü|ün|ünde|de|den|ler|leri|lerde|lerinde)?(?!\w))"
)
DATED_START_RE = re.compile(rf"^\s*(?:[-*+]\s+)?(?:\*\*|__)?{_DAY_MARKER}", re.IGNORECASE)
DATED_INLINE_RE = re.compile(rf"\(\s*{_DAY_MARKER}\s*\)", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*[-*+]\s")


class OwnerOpError(Exception):
    """A typed edit that cannot be applied exactly as declared."""

    def __init__(self, category: str, reason: str) -> None:
        super().__init__(reason)
        self.category = category


def _text(value: Any, label: str, *, allow_empty: bool = False, one_line: bool = False) -> str:
    if not isinstance(value, str):
        raise OwnerOpError("input_invalid", f"{label} must be text")
    if not allow_empty and not value.strip():
        raise OwnerOpError("input_invalid", f"{label} must be non-empty text")
    if one_line and ("\n" in value or "\r" in value):
        raise OwnerOpError("input_invalid", f"{label} must be one line")
    if len(value) > MAX_OP_TEXT:
        raise OwnerOpError("input_invalid", f"{label} exceeds {MAX_OP_TEXT} characters")
    return value


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


# ---------------------------------------------------------------------------
# Placeholders
# ---------------------------------------------------------------------------


class PlaceholderContext:
    """Resolve `{{revision}}` and `{{next_id:PREFIX}}` deterministically.

    `next_id` scans the target file for `PREFIX-<number>` and allocates the next
    free number. Allocations made earlier in the same payload are remembered,
    so two new facts in one commit never share an id.
    """

    def __init__(self, revision: int) -> None:
        self.revision = revision
        self._allocated: dict[tuple[str, str], tuple[int, int]] = {}

    def resolve(self, value: str, *, path: str, file_text: str) -> str:
        def substitute(match: re.Match[str]) -> str:
            if match.group(1) == "revision":
                return str(self.revision)
            prefix = match.group(2)
            key = (path, prefix)
            if key not in self._allocated:
                found = re.findall(rf"\b{re.escape(prefix)}-(\d+)\b", file_text)
                # Keep the file's zero padding (PC-021 -> PC-022).
                width = max((len(number) for number in found), default=1)
                self._allocated[key] = (max((int(number) for number in found), default=0), width)
            number, width = self._allocated[key]
            self._allocated[key] = (number + 1, width)
            return f"{prefix}-{str(number + 1).zfill(width)}"

        return PLACEHOLDER_RE.sub(substitute, value)

    def resolve_any(self, value: Any, *, path: str, file_text: str) -> Any:
        if isinstance(value, str):
            return self.resolve(value, path=path, file_text=file_text)
        if isinstance(value, list):
            return [self.resolve_any(item, path=path, file_text=file_text) for item in value]
        if isinstance(value, dict):
            return {key: self.resolve_any(item, path=path, file_text=file_text) for key, item in value.items()}
        return value


# ---------------------------------------------------------------------------
# YAML: the restricted shape used by current_state.yaml
# ---------------------------------------------------------------------------


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_content(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _line_key(line: str) -> re.Match[str] | None:
    return LINE_KEY_RE.match(line.rstrip("\r\n"))


def _key_match(line: str, key: str, indent: int) -> bool:
    if _indent(line) != indent:
        return False
    match = _line_key(line)
    if match is None:
        return False
    return next(group for group in (match.group("dq"), match.group("sq"), match.group("bare")) if group is not None) == key


def _key_token(line: str) -> str:
    """The key exactly as the line writes it, quotes included."""

    match = _line_key(line)
    return match.group("raw") if match else line.split(":", 1)[0].strip()


def _key_parts(key_path: str) -> list[str]:
    """Split `player.stats."Kılıç Ustalığı"` into its keys."""

    parts: list[str] = []
    position = 0
    while True:
        match = KEY_SEGMENT_RE.match(key_path, position)
        if match is None:
            break
        parts.append(next(group for group in match.groups() if group is not None))
        position = match.end()
        if position == len(key_path):
            return parts
        if key_path[position] != ".":
            break
        position += 1
    raise OwnerOpError(
        "input_invalid",
        f"key path '{key_path}' must be dot-separated keys; quote a key with spaces, as in player.stats.\"Kılıç Ustalığı\"",
    )


_block_end = plain_yaml.value_end  # one rule for where a value ends, for the writer and every reader


def _locate_key(lines: list[str], key_path: str) -> int:
    parts = _key_parts(key_path)
    if parts[0] in PROTECTED_YAML_KEYS:
        raise OwnerOpError("input_invalid", f"'{parts[0]}' is managed by the writer and cannot be edited")
    start, end, indent = 0, len(lines), 0
    found = -1
    for depth, part in enumerate(parts):
        matches = [index for index in range(start, end) if _key_match(lines[index], part, indent)]
        if not matches:
            scope = ".".join(parts[:depth]) or "the top level"
            raise OwnerOpError("candidate_invalid", f"key '{part}' does not exist under {scope}; typed edits never create keys")
        if len(matches) > 1:
            raise OwnerOpError("candidate_invalid", f"key '{'.'.join(parts[: depth + 1])}' appears more than once")
        found = matches[0]
        if depth == len(parts) - 1:
            break
        child_start = found + 1
        child_end = _block_end(lines, found)
        children = [index for index in range(child_start, child_end) if _is_content(lines[index])]
        if not children:
            raise OwnerOpError("candidate_invalid", f"'{'.'.join(parts[: depth + 1])}' has no nested keys")
        start, end, indent = child_start, child_end, _indent(lines[children[0]])
    return found


def _after_key(line: str) -> str:
    """What stands behind the key of a mapping line; the key itself may hold a colon."""

    match = _line_key(line)
    return (line[match.end() :] if match else line.split(":", 1)[1]).strip()


def _inline_value(line: str) -> str:
    return plain_yaml.strip_comment(_after_key(line))


def _remark(value: str) -> str:
    """The comment behind a value; '' when there is none."""

    return value[len(plain_yaml.strip_comment(value)) :].strip()


def _quoted(text: str) -> str:
    return LINE_END_RE.sub(lambda match: f"\\u{ord(match.group()):04x}", json.dumps(text, ensure_ascii=False))


def _render_scalar(value: Any, label: str) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return json.dumps(value)
    if isinstance(value, str):
        if "\n" in value or "\r" in value:
            raise OwnerOpError("input_invalid", f"{label} must be one line in current_state.yaml")
        # Enum-like tokens (scene modes, phases) stay bare, as the templates write them.
        if re.fullmatch(r"[a-z][a-z0-9_]*", value) and value not in YAML_RESERVED_WORDS:
            return value
        return _quoted(value)
    raise OwnerOpError("input_invalid", f"{label} must be text, a number, true, false, or null")


def _decode_item(raw: str) -> str:
    return plain_yaml.scalar(raw, item=True)


def _read_list(lines: list[str], index: int, key_path: str) -> list[str]:
    inline = _inline_value(lines[index])
    items: list[str] = []
    for line in lines[index + 1 : _block_end(lines, index)]:
        if not _is_content(line):
            continue
        item = plain_yaml.after_dash(line)
        if item is None:
            raise OwnerOpError("candidate_invalid", f"'{key_path}' is a mapping, not a list")
        items.append(_decode_item(item))
    if not inline or (items and inline.startswith("#")):  # over a list, even `#2 tonight` is a remark
        return items
    if items:
        raise OwnerOpError("candidate_invalid", f"'{key_path}' mixes an inline value with list items")
    try:
        decoded = json.loads(inline)
    except json.JSONDecodeError:
        decoded = plain_yaml.inline_list(inline) if plain_yaml.only_texts(inline) else None
    if not isinstance(decoded, list) or not all(isinstance(item, str) for item in decoded):
        raise OwnerOpError("candidate_invalid", f"'{key_path}' is not a list of text items")
    return decoded


def _write_value(lines: list[str], index: int, rendered: list[str]) -> None:
    end = _block_end(lines, index)
    newline = "\r\n" if lines[index].endswith("\r\n") else "\n"
    # Keep trailing blank lines that separate this key from the next block.
    while end > index + 1 and not lines[end - 1].strip():
        end -= 1
    lines[index:end] = [line + newline for line in rendered]


def _set_key(lines: list[str], key_path: str, value: Any, label: str) -> None:
    index = _locate_key(lines, key_path)
    end = _block_end(lines, index)
    inline = _inline_value(lines[index])
    nested = [line for line in lines[index + 1 : end] if _is_content(line)]
    block_scalar = inline.startswith(("|", ">"))
    mapping = nested and not block_scalar and any(plain_yaml.after_dash(line) is None for line in nested)
    if inline.startswith("{") or mapping:
        raise OwnerOpError("candidate_invalid", f"'{key_path}' holds nested keys; set its children instead")
    if inline.startswith("[") or (nested and not block_scalar):
        if isinstance(value, list):
            # The intent is plain, and a refused commit costs a whole round trip.
            _set_list(lines, key_path, [] if value == [] else _items(value, label))
            return
        raise OwnerOpError("candidate_invalid", f"'{key_path}' is a list; use list_add, list_remove, or list_set")
    if isinstance(value, (list, dict)):
        raise OwnerOpError("input_invalid", f"{label} must be a scalar; use list_set for lists")
    head = f"{' ' * _indent(lines[index])}{_key_token(lines[index])}: {_render_scalar(value, label)}"
    comments = [] if block_scalar else [line.rstrip() for line in lines[index + 1 : end] if line.lstrip().startswith("#")]
    _write_value(lines, index, [f"{head}  {_remark(_after_key(lines[index]))}".rstrip(), *comments])


def put_list(lines: list[str], index: int, items: list[str]) -> None:
    """Make `items` the list of the key on `lines[index]`.

    An item that stays keeps its line and the comments right above it. The comments above one that goes pass to the
    next item with none of its own, so a heading over several items goes with the last of them.
    """

    prefix = " " * _indent(lines[index])
    dash = f"{prefix}  - "
    needed = list(items)
    kept: dict[str, list[list[str]]] = {}
    above: list[str] = []  # the comments and blank lines since the last item
    passed: list[str] = []  # comments an item that goes hands to the next one
    for line in (line.rstrip("\r\n") for line in lines[index + 1 : _block_end(lines, index)]):
        raw = plain_yaml.after_dash(line)
        if raw is None:
            above += [] if _is_content(line) else [line]
            continue
        dash = " " * _indent(line) + "- "
        item = _decode_item(raw)
        above = above if any(text.strip() for text in above) else passed + above
        if item in needed:
            needed.remove(item)
            kept.setdefault(item, []).append([*above, line])
            passed = []
        else:
            passed = [text for text in above if text.strip()]
        above = []
    value = _after_key(lines[index])
    remark = value if value.startswith("#") else _remark(value)
    if items:
        remark = re.sub(r"^#(?=\d)", "# ", remark)  # straight behind the colon, `#2` would read as the value
    head = f"{prefix}{_key_token(lines[index])}:{'' if items else ' []'}  {remark}".rstrip()
    rows = [kept[item].pop(0) if kept.get(item) else [dash + _quoted(item)] for item in items]
    _write_value(lines, index, [head, *(line for row in rows for line in row), *above])


def _set_list(lines: list[str], key_path: str, items: list[str]) -> None:
    put_list(lines, _locate_key(lines, key_path), items)


def _items(value: Any, label: str) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value:
        raise OwnerOpError("input_invalid", f"{label} must be text or a non-empty array of text")
    items: list[str] = []
    for position, item in enumerate(value):
        text = _text(item, f"{label}[{position}]", one_line=True).strip()
        items.append(text)
    return items


def apply_yaml_ops(text: str, ops: list[dict[str, Any]], *, label: str) -> str:
    lines = text.splitlines(keepends=True)
    for position, op in enumerate(ops):
        op_label = f"{label}.ops[{position}]"
        kind = op["op"]
        if kind == "set":
            if "values" in op:
                values = op["values"]
                if not isinstance(values, dict) or not values:
                    raise OwnerOpError("input_invalid", f"{op_label}.values must be a non-empty object")
                for key_path, value in values.items():
                    _set_key(lines, key_path, value, f"{op_label}.values.{key_path}")
            else:
                _set_key(lines, _text(op.get("key"), f"{op_label}.key", one_line=True), op.get("value"), f"{op_label}.value")
            continue
        key_path = _text(op.get("key"), f"{op_label}.key", one_line=True)
        index = _locate_key(lines, key_path)
        current = _read_list(lines, index, key_path)
        if kind == "list_set":
            raw = op.get("items")
            items = [] if raw == [] else _items(raw, f"{op_label}.items")
            _set_list(lines, key_path, items)
        elif kind == "list_add":
            additions = [item for item in _items(op.get("items"), f"{op_label}.items") if item not in current]
            if additions:
                _set_list(lines, key_path, current + additions)
        elif kind == "list_remove":
            removals = _items(op.get("items"), f"{op_label}.items")
            missing = [item for item in removals if item not in current]
            if missing:
                raise OwnerOpError(
                    "candidate_invalid",
                    f"{op_label}: {missing} not in '{key_path}'; current items: {current}",
                )
            _set_list(lines, key_path, [item for item in current if item not in removals])
    return "".join(lines)


# ---------------------------------------------------------------------------
# Markdown: sections addressed by heading, tables addressed by first cell
# ---------------------------------------------------------------------------


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    found: list[tuple[int, int, str]] = []
    fenced = False
    for index, line in enumerate(lines):
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = HEADING_RE.match(line.rstrip("\r\n"))
        if match:
            found.append((index, len(match.group(1)), match.group(2).strip()))
    return found


def _parse_heading_address(value: Any, label: str) -> tuple[int | None, str]:
    text = _text(value, label, one_line=True).strip()
    match = HEADING_RE.match(text)
    if match:
        return len(match.group(1)), match.group(2).strip()
    return None, text


def _section_end(lines: list[str], headings: list[tuple[int, int, str]], index: int, level: int) -> int:
    for line_index, line_level, _ in headings:
        if line_index > index and line_level <= level:
            return line_index
    return len(lines)


def _find_section(lines: list[str], heading: Any, under: Any, label: str) -> tuple[int, int, int]:
    """Return (heading line, body end, level) for one uniquely addressed heading."""

    headings = _headings(lines)
    scope_start, scope_end = 0, len(lines)
    if under is not None:
        parent_level, parent_text = _parse_heading_address(under, f"{label}.under")
        parents = [
            item for item in headings if item[2] == parent_text and (parent_level is None or item[1] == parent_level)
        ]
        if len(parents) != 1:
            raise OwnerOpError(
                "candidate_invalid",
                f"{label}.under '{parent_text}' matched {len(parents)} headings; expected exactly one",
            )
        parent_index, parent_lvl, _ = parents[0]
        scope_start, scope_end = parent_index + 1, _section_end(lines, headings, parent_index, parent_lvl)
    level, title = _parse_heading_address(heading, f"{label}.heading")
    matches = [
        item
        for item in headings
        if scope_start <= item[0] < scope_end and item[2] == title and (level is None or item[1] == level)
    ]
    if len(matches) != 1:
        nearby = [item[2] for item in headings if scope_start <= item[0] < scope_end][:24]
        hint = "add 'under' or consolidate the duplicates" if matches else f"headings here: {nearby}"
        raise OwnerOpError(
            "candidate_invalid",
            f"{label}.heading '{title}' matched {len(matches)} headings; expected exactly one ({hint})",
        )
    index, found_level, _ = matches[0]
    return index, _section_end(lines, headings, index, found_level), found_level


def _body_lines(value: str, newline: str) -> list[str]:
    body = value.replace("\r\n", "\n").strip("\n")
    return [line + newline for line in body.split("\n")]


def _last_content(lines: list[str], start: int, end: int) -> int:
    """Index just after the last non-blank line in lines[start:end], or start."""

    cursor = end
    while cursor > start and not lines[cursor - 1].strip():
        cursor -= 1
    return cursor


def _ensure_line_break(lines: list[str], index: int, newline: str) -> None:
    if index > 0 and not lines[index - 1].endswith(("\n", "\r")):
        lines[index - 1] += newline


def _append(lines: list[str], op: dict[str, Any], label: str, newline: str) -> None:
    body = _body_lines(_text(op.get("text"), f"{label}.text"), newline)
    if op.get("heading") is None:
        insert_at = _last_content(lines, 0, len(lines))
        _ensure_line_break(lines, insert_at, newline)
        lines[insert_at:insert_at] = ([newline] if insert_at else []) + body
        return
    index, end, _ = _find_section(lines, op.get("heading"), op.get("under"), label)
    insert_at = _last_content(lines, index + 1, end)
    if insert_at == index + 1:
        body = [newline] + body
        if end == index + 1 and end < len(lines):
            body = body + [newline]
    _ensure_line_break(lines, insert_at, newline)
    lines[insert_at:insert_at] = body


def _replace_section(lines: list[str], op: dict[str, Any], label: str, newline: str) -> None:
    index, end, _ = _find_section(lines, op.get("heading"), op.get("under"), label)
    body = _body_lines(_text(op.get("text"), f"{label}.text"), newline)
    trailing = [newline] if end < len(lines) else []
    lines[index + 1 : end] = [newline] + body + trailing


def _remove_section(lines: list[str], op: dict[str, Any], label: str) -> None:
    index, end, _ = _find_section(lines, op.get("heading"), op.get("under"), label)
    del lines[index:end]


def _update_fields(lines: list[str], op: dict[str, Any], label: str, newline: str) -> None:
    """Set `- Field: value` lines in one section, adding the fields it lacks at its end.

    On an entity note the writer keeps each replaced live value in `## History`,
    so a changed role, home, or routine is set in place, never stacked.
    """

    values = op.get("values")
    if not isinstance(values, dict) or not values:
        raise OwnerOpError("input_invalid", f"{label}.values must be a non-empty object of field -> one-line value")
    wanted: dict[str, str] = {}
    for field, value in values.items():
        name = _text(field, f"{label}.values key", one_line=True).strip()
        if not name or ":" in name:
            raise OwnerOpError("input_invalid", f"{label}.values key '{name}' must be a field label without ':'")
        wanted[name] = _text(value, f"{label}.values[{name}]", allow_empty=True, one_line=True).strip()
    index, end, _ = _find_section(lines, op.get("heading"), op.get("under"), label)
    hidden = _comment_mask(lines)
    for row in range(index + 1, end):
        if hidden[row]:
            continue
        for field in list(wanted):
            match = re.match(rf"^(\s*[-*+]\s+){re.escape(field)}[ \t]*:", lines[row])
            if match:
                ending = lines[row][len(lines[row].rstrip("\r\n")) :] or newline
                lines[row] = f"{match.group(1)}{field}: {wanted.pop(field)}".rstrip() + ending
                break
    if wanted:
        insert_at = _last_content(lines, index + 1, end)
        added = [f"- {field}: {value}".rstrip() + newline for field, value in wanted.items()]
        if insert_at == index + 1:
            added = [newline] + added
        _ensure_line_break(lines, insert_at, newline)
        lines[insert_at:insert_at] = added


def _insert_section(lines: list[str], op: dict[str, Any], label: str, newline: str) -> None:
    level, title = _parse_heading_address(op.get("heading"), f"{label}.heading")
    if level is None:
        raise OwnerOpError("input_invalid", f"{label}.heading must include its # level, e.g. '### {title}'")
    body = _body_lines(_text(op.get("text"), f"{label}.text"), newline)
    headings = _headings(lines)
    scope_start, scope_end = 0, len(lines)
    if op.get("under") is not None:
        parent_index, scope_end, parent_level = _find_section(lines, op.get("under"), None, f"{label}.under")
        scope_start = parent_index + 1
        if level <= parent_level:
            raise OwnerOpError("input_invalid", f"{label}.heading must be deeper than its parent heading")
    duplicates = [item for item in headings if scope_start <= item[0] < scope_end and item[2] == title]
    if duplicates:
        raise OwnerOpError(
            "candidate_invalid",
            f"{label}: a heading '{title}' already exists here; use replace_section instead of stacking another",
        )
    insert_at = _last_content(lines, scope_start, scope_end)
    _ensure_line_break(lines, insert_at, newline)
    block = [newline, f"{'#' * level} {title}{newline}", newline] + body
    # Existing blank lines after the insertion point already separate the new
    # section from whatever follows; add one only when a heading follows directly.
    if insert_at == scope_end and scope_end < len(lines):
        block.append(newline)
    lines[insert_at:insert_at] = block


def _table_bounds(lines: list[str], start: int, end: int, table: int, label: str) -> tuple[int, int]:
    tables: list[tuple[int, int]] = []
    cursor = start
    while cursor < end:
        if lines[cursor].lstrip().startswith("|"):
            first = cursor
            while cursor < end and lines[cursor].lstrip().startswith("|"):
                cursor += 1
            if cursor - first >= 2 and TABLE_SEPARATOR_RE.match(lines[first + 1].strip()):
                tables.append((first, cursor))
        else:
            cursor += 1
    if not isinstance(table, int) or isinstance(table, bool) or not 0 <= table < len(tables):
        raise OwnerOpError("candidate_invalid", f"{label}: table {table} not found ({len(tables)} table(s) in scope)")
    return tables[table]


def _split_row(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", row)]


def _row_text(cells: list[str], newline: str) -> str:
    escaped = [re.sub(r"(?<!\\)\|", r"\\|", cell) for cell in cells]
    return "| " + " | ".join(escaped) + " |" + newline


def _set_cells(
    lines: list[str], op: dict[str, Any], header_row: int, row_index: int, key_width: int, label: str, newline: str
) -> None:
    """Change the named columns of one row and leave the others as they are.

    A table with a `Revision` column gets this commit's revision unless the
    op sets that column itself, so a row never needs retyping to stay stamped.
    """

    changes = op.get("cells")
    if not isinstance(changes, dict) or not changes:
        raise OwnerOpError("input_invalid", f"{label}.cells must map column names to their new text")
    header = _split_row(lines[header_row])
    positions = {name.casefold(): position for position, name in enumerate(header)}
    row = _split_row(lines[row_index])
    row += [""] * (len(header) - len(row))
    named: set[int] = set()
    for name, value in changes.items():
        position = positions.get(str(name).strip().casefold())
        if position is None:
            raise OwnerOpError("candidate_invalid", f"{label}: no column '{name}'; columns: {header}")
        if position < key_width:
            raise OwnerOpError("input_invalid", f"{label}: '{name}' is part of the key; use upsert_row to rename a row")
        row[position] = _text(value, f"{label}.cells[{name}]", allow_empty=True, one_line=True).strip()
        named.add(position)
    stamp = positions.get("revision")
    if stamp is not None and stamp not in named and op.get("stamp") is not None:
        row[stamp] = str(op["stamp"])
    lines[row_index] = _row_text(row, newline)


def _table_op(lines: list[str], op: dict[str, Any], label: str, newline: str) -> None:
    if op.get("heading") is not None:
        index, end, _ = _find_section(lines, op.get("heading"), op.get("under"), label)
        start = index + 1
    else:
        start, end = 0, len(lines)
    first, last = _table_bounds(lines, start, end, op.get("table", 0), label)
    columns = len(_split_row(lines[first]))
    # A row is keyed by its first cell, or by its first several cells when one
    # column is not unique (From | Direction | To in a relationship map).
    raw_key = op.get("key")
    key_cells = raw_key if isinstance(raw_key, list) else [raw_key]
    if not key_cells or len(key_cells) > columns:
        raise OwnerOpError("input_invalid", f"{label}.key must name 1 to {columns} leading cells")
    key = [_text(cell, f"{label}.key", one_line=True).strip() for cell in key_cells]
    width = len(key)
    rows = [index for index in range(first + 2, last) if _split_row(lines[index])[:width] == key]
    if len(rows) > 1:
        raise OwnerOpError(
            "candidate_invalid",
            f"{label}: key {key} matches {len(rows)} rows; give more leading cells so it names one row",
        )
    if op["op"] == "delete_row":
        if not rows:
            keys = [_split_row(lines[index])[:width] for index in range(first + 2, last)][:40]
            raise OwnerOpError("candidate_invalid", f"{label}: no row with key {key}; keys: {keys}")
        del lines[rows[0]]
        return
    if op["op"] == "set_cells":
        if not rows:
            keys = [_split_row(lines[index])[:width] for index in range(first + 2, last)][:40]
            raise OwnerOpError("candidate_invalid", f"{label}: no row with key {key}; add it with upsert_row; keys: {keys}")
        _set_cells(lines, op, first, rows[0], width, label, newline)
        return
    raw_cells = op.get("cells")
    if not isinstance(raw_cells, list) or len(raw_cells) != columns:
        raise OwnerOpError("input_invalid", f"{label}.cells must list exactly {columns} cells")
    cells = [_text(cell, f"{label}.cells[{position}]", allow_empty=True, one_line=True).strip() for position, cell in enumerate(raw_cells)]
    if cells[:width] != key:
        raise OwnerOpError("input_invalid", f"{label}.cells must start with the key {key}")
    row = _row_text(cells, newline)
    if rows:
        lines[rows[0]] = row
    else:
        _ensure_line_break(lines, last, newline)
        lines.insert(last, row)


def _replace_exact(lines: list[str], op: dict[str, Any], label: str) -> list[str]:
    text = "".join(lines)
    old = _text(op.get("old"), f"{label}.old")
    new = op.get("new")
    if not isinstance(new, str):
        raise OwnerOpError("input_invalid", f"{label}.new must be text")
    count = text.count(old)
    if count != 1:
        raise OwnerOpError("candidate_invalid", f"{label}.old matched {count} times; expected exactly one")
    return text.replace(old, new, 1).splitlines(keepends=True)


def apply_markdown_ops(text: str, ops: list[dict[str, Any]], *, label: str) -> str:
    newline = _newline(text)
    lines = text.splitlines(keepends=True)
    for position, op in enumerate(ops):
        op_label = f"{label}.ops[{position}]"
        kind = op["op"]
        if kind == "append":
            _append(lines, op, op_label, newline)
        elif kind == "replace_section":
            _replace_section(lines, op, op_label, newline)
        elif kind == "remove_section":
            _remove_section(lines, op, op_label)
        elif kind == "insert_section":
            _insert_section(lines, op, op_label, newline)
        elif kind == "update_fields":
            _update_fields(lines, op, op_label, newline)
        elif kind in {"upsert_row", "set_cells", "delete_row"}:
            _table_op(lines, op, op_label, newline)
        elif kind == "replace":
            lines = _replace_exact(lines, op, op_label)
    result = "".join(lines)
    return result if result.endswith(("\n", "\r")) else result + newline


# ---------------------------------------------------------------------------
# Entry points used by the RPG writer
# ---------------------------------------------------------------------------


def parse_ops(value: Any, *, relative: str, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise OwnerOpError("input_invalid", f"{label}.ops must be a non-empty array")
    if len(value) > MAX_OPS:
        raise OwnerOpError("input_invalid", f"{label}.ops exceeds {MAX_OPS}")
    allowed = YAML_OPS if relative.endswith((".yaml", ".yml")) else MARKDOWN_OPS
    if not relative.endswith((".yaml", ".yml", ".md")):
        raise OwnerOpError("input_invalid", f"{label}: typed ops support YAML and Markdown owners only")
    parsed: list[dict[str, Any]] = []
    for position, op in enumerate(value):
        op_label = f"{label}.ops[{position}]"
        if not isinstance(op, dict) or not isinstance(op.get("op"), str):
            raise OwnerOpError("input_invalid", f"{op_label} must be an object with an 'op' name")
        if op["op"] not in allowed:
            raise OwnerOpError(
                "input_invalid",
                f"{op_label}.op '{op['op']}' is not available for {relative}; use one of: {', '.join(sorted(allowed))}",
            )
        parsed.append(op)
    return parsed


def apply_ops(
    text: str,
    ops: list[dict[str, Any]],
    *,
    relative: str,
    label: str,
    placeholders: PlaceholderContext,
) -> str:
    """Apply typed ops to one owner's text after resolving placeholders."""

    stamped = [{**op, "stamp": "{{revision}}"} if op.get("op") == "set_cells" else op for op in ops]
    resolved = [placeholders.resolve_any(op, path=relative, file_text=text) for op in stamped]
    if relative.endswith((".yaml", ".yml")):
        return apply_yaml_ops(text, resolved, label=label)
    return apply_markdown_ops(text, resolved, label=label)


def stamp_revision(text: str, revision: int) -> str:
    """Set a single `As of revision: N` stamp, if the file carries exactly one."""

    matches = list(REVISION_STAMP_RE.finditer(text))
    if len(matches) != 1:
        return text
    match = matches[0]
    return text[: match.start()] + f"{match.group(1)}{revision}{match.group(3)}" + text[match.end() :]


def set_scene_frame(text: str, *, scene_id: str, scene_mode: str, resume_anchor: str) -> str:
    """Copy checkpoint fields into current_state.yaml's scene frame."""

    lines = text.splitlines(keepends=True)
    for key, value in (
        ("scene_frame.scene_id", scene_id),
        ("scene_frame.mode", scene_mode),
        ("scene_frame.resume_anchor", resume_anchor),
    ):
        _set_key(lines, key, value, f"checkpoint -> {key}")
    return "".join(lines)


def set_open_choices(text: str, choices: list[str]) -> str:
    """Replace current_state.yaml's `current_scene.open_choices` list."""

    lines = text.splitlines(keepends=True)
    _set_list(lines, "current_scene.open_choices", choices)
    return "".join(lines)


def key_block(text: str, key_path: str) -> str | None:
    """One YAML key and its value as written, or None when it is absent or ambiguous."""

    lines = text.splitlines(keepends=True)
    try:
        index = _locate_key(lines, key_path)
    except OwnerOpError:
        return None
    return "".join(lines[index : _block_end(lines, index)])


def table_rows(text: str, table: int = 0) -> tuple[list[str], list[list[str]]]:
    """Header cells and data rows of one Markdown table; ([], []) when there is none."""

    lines = text.splitlines(keepends=True)
    try:
        first, last = _table_bounds(lines, 0, len(lines), table, "table")
    except OwnerOpError:
        return [], []
    return _split_row(lines[first]), [_split_row(line) for line in lines[first + 2 : last]]


def _section_bounds(lines: list[str], title: str, level: int = 2) -> tuple[int, int] | None:
    """(heading line, end) of the one heading with this title and level, else None."""

    headings = _headings(lines)
    matches = [item for item in headings if item[1] == level and item[2].casefold() == title.casefold()]
    if len(matches) != 1:
        return None
    index = matches[0][0]
    return index, _section_end(lines, headings, index, level)


def section_body(text: str, title: str, level: int = 2) -> list[str] | None:
    """The lines under one uniquely titled heading, subsections included; None without it."""

    lines = text.splitlines(keepends=True)
    bounds = _section_bounds(lines, title, level)
    return None if bounds is None else lines[bounds[0] + 1 : bounds[1]]


def set_fields(text: str, title: str, values: dict[str, str]) -> str:
    """Set `- Field: value` lines in one level-2 section; append the fields it lacks.

    Lines inside HTML comments are guidance, never fields.
    """

    lines = text.splitlines(keepends=True)
    bounds = _section_bounds(lines, title)
    if bounds is None:
        raise OwnerOpError("candidate_invalid", f"expected exactly one '## {title}' section")
    newline = _newline(text)
    hidden = _comment_mask(lines)
    missing = dict(values)
    for index in range(bounds[0] + 1, bounds[1]):
        for field in list(missing):
            match = re.match(rf"^(\s*[-*]\s+){re.escape(field)}:", lines[index])
            if match and not hidden[index]:
                lines[index] = f"{match.group(1)}{field}: {missing.pop(field)}".rstrip() + newline
                break
    insert_at = _last_content(lines, bounds[0] + 1, bounds[1])
    _ensure_line_break(lines, insert_at, newline)
    lines[insert_at:insert_at] = [f"- {field}: {value}".rstrip() + newline for field, value in missing.items()]
    return "".join(lines)


def core_status(text: str) -> str:
    """The `- Status:` value in a note's `## Core` section, lower-cased; "" when absent."""

    lines = text.splitlines(keepends=True)
    bounds = _section_bounds(lines, "Core")
    if bounds is None:
        return ""
    for line in lines[bounds[0] + 1 : bounds[1]]:
        match = re.match(r"^\s*[-*]\s+Status:[ \t]*(.*?)\s*$", line)
        if match:
            return match.group(1).strip().casefold()
    return ""


# ---------------------------------------------------------------------------
# `## Now` budget
# ---------------------------------------------------------------------------


def _comment_mask(lines: list[str]) -> list[bool]:
    """True for each line that sits in, opens, or closes an HTML comment."""

    mask: list[bool] = []
    inside = False
    for line in lines:
        opens = "<!--" in line
        mask.append(inside or opens)
        if opens and "-->" not in line.split("<!--", 1)[1]:
            inside = True
        elif inside and "-->" in line:
            inside = False
    return mask


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def _entry_end(body: list[str], hidden: list[bool], start: int) -> int:
    """The line after a dated entry: every following line indented deeper than
    its first line belongs to it, wrapped text and nested bullets alike, also
    across a blank line. A line at the same or a smaller indent ends it."""

    base = _indent(body[start])
    end = scan = start + 1
    while scan < len(body) and not hidden[scan]:
        if body[scan].strip():
            if _indent(body[scan]) <= base:
                break
            end = scan + 1
        scan += 1
    return end


def _now_entries(body: list[str], hidden: list[bool]) -> list[tuple[int, int, int]]:
    """(start, end, day) for every dated entry in a `## Now` body.

    An entry is a dated line plus the deeper-indented lines under it; a dated
    line nested under another entry moves with that entry.
    """

    entries: list[tuple[int, int, int]] = []
    index = 0
    while index < len(body):
        line = body[index]
        match = None if hidden[index] else (DATED_START_RE.match(line) or DATED_INLINE_RE.search(line))
        if match is None:
            index += 1
            continue
        end = _entry_end(body, hidden, index)
        entries.append((index, end, int(next(day for day in match.groups() if day))))
        index = end
    return entries


def _now_size(body: list[str], hidden: list[bool]) -> int:
    text = "".join(line for line, comment in zip(body, hidden) if not comment)
    return len(text.replace("\r\n", "\n").strip())


def now_status(text: str) -> tuple[int, int] | None:
    """(characters, dated entries) of a note's `## Now` section; None without one.

    Characters exclude the HTML guidance comment and surrounding blank lines.
    """

    lines = text.splitlines(keepends=True)
    bounds = _section_bounds(lines, "Now")
    if bounds is None:
        return None
    body = lines[bounds[0] + 1 : bounds[1]]
    hidden = _comment_mask(body)
    return _now_size(body, hidden), len(_now_entries(body, hidden))


def now_over_budget(text: str) -> bool:
    status = now_status(text)
    return status is not None and (status[0] > NOW_MAX_CHARS or status[1] > NOW_MAX_DATED)


def _history_line(line: str, first: bool) -> str:
    """A moved line, made a list item when it was a plain paragraph line."""

    if first and not BULLET_RE.match(line):
        return "- " + line.lstrip()
    return line


def fold_now(text: str) -> tuple[str, int]:
    """Move the oldest dated `## Now` entries into `## History` until Now fits.

    Oldest means the lowest day number, then the earliest line. Undated lines
    stay where they are. `## History` is created right after `## Now` when the
    note has none. Returns the new text and the number of entries moved.
    """

    lines = text.splitlines(keepends=True)
    bounds = _section_bounds(lines, "Now")
    if bounds is None:
        return text, 0
    newline = _newline(text)
    start, end = bounds[0] + 1, bounds[1]
    body = lines[start:end]
    hidden = _comment_mask(body)
    entries = _now_entries(body, hidden)
    removed: set[int] = set()
    moved: list[tuple[int, int, int]] = []

    def remaining(rows: list[str]) -> list[str]:
        return [line for position, line in enumerate(rows) if position not in removed]

    def over() -> bool:
        kept_hidden = [flag for position, flag in enumerate(hidden) if position not in removed]
        return _now_size(remaining(body), kept_hidden) > NOW_MAX_CHARS or len(entries) - len(moved) > NOW_MAX_DATED

    candidates = sorted(entries, key=lambda item: (item[2], item[0]))
    while candidates and over():
        entry = candidates.pop(0)
        moved.append(entry)
        removed.update(range(entry[0], entry[1]))
    if not moved:
        return text, 0

    kept: list[str] = []
    for line in remaining(body):
        if not line.strip() and kept and not kept[-1].strip():
            continue  # a removed paragraph leaves no double blank line behind
        kept.append(line)
    moved_lines: list[str] = []
    for entry_start, entry_end, _ in sorted(moved, key=lambda item: (item[2], item[0])):
        for offset, line in enumerate(body[entry_start:entry_end]):
            line = _history_line(line, offset == 0)
            moved_lines.append(line if line.endswith(("\n", "\r")) else line + newline)
    lines[start:end] = kept

    history = _section_bounds(lines, "History")
    if history is not None:
        insert_at = _last_content(lines, history[0] + 1, history[1])
        block = moved_lines
        if insert_at == history[0] + 1:
            block = [newline] + block
            if history[1] == history[0] + 1 and history[1] < len(lines):
                block.append(newline)
        _ensure_line_break(lines, insert_at, newline)
        lines[insert_at:insert_at] = block
    else:
        now_end = _section_bounds(lines, "Now")[1]  # type: ignore[index]
        insert_at = _last_content(lines, 0, now_end)
        _ensure_line_break(lines, insert_at, newline)
        block = [newline, f"## History{newline}", newline] + moved_lines
        # Blank lines after the insertion point already separate the next heading.
        if insert_at == now_end and now_end < len(lines):
            block.append(newline)
        lines[insert_at:insert_at] = block
    return "".join(lines), len(moved)


def stacked_headings(text: str, *, minimum: int = 3) -> list[tuple[str, int]]:
    """Find headings repeated with only numbers or a parenthetical changed.

    A note that grows "Current State (day 22)", "Current State (day 72)", ...
    has stacked layers that contradict each other; it should be replaced in
    place. Normal repeated structure (one heading per entity) does not match,
    because those headings differ in their words.
    """

    counts: dict[str, int] = {}
    labels: dict[str, str] = {}
    for _, level, title in _headings(text.splitlines(keepends=True)):
        normalized = re.sub(r"\([^)]*\)", "", title)
        normalized = re.sub(r"\d+", "#", normalized).strip(" -:—").casefold()
        normalized = re.sub(r"\s+", " ", normalized)
        if not normalized:
            continue
        key = f"{level}:{normalized}"
        counts[key] = counts.get(key, 0) + 1
        labels.setdefault(key, title)
    return [(labels[key], count) for key, count in counts.items() if count >= minimum]
