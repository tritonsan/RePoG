"""Read one value of the campaign's small YAML files exactly as the writer stored it.

The writer (`owner_ops`) stores free text as a JSON string, so a stored value
may hold ` #`, a comma, or an escaped quote. A reader that cuts at ` #` or
strips quotes by itself turns `"Room #4"` into `"Room` and loses the note it
names. Every helper that reads such a value goes through this module.

This is not a YAML parser. It reads what the templates, the writer, and a
careful hand produce: plain and quoted scalars, lists of them inline or one
item to a line, and comments beside them or on lines of their own.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

_QUOTED = {'"': re.compile(r'"(?:[^"\\]|\\.)*"'), "'": re.compile(r"'(?:[^']|'')*'")}
_ESCAPED = re.compile(r'\\(["\\/])')
_LEAD = re.compile(r"(?:-\s+)?(?:[\w.-]+:\s+)?")  # what a whole line has before its value
_SETTING = re.compile(r"[a-z0-9~+-][\w.:+-]*")  # a number, a date, or the one lowercase word settings are written as


def _quoted_at(text: str, index: int) -> re.Match[str] | None:
    pattern = _QUOTED.get(text[index : index + 1])
    return pattern.match(text, index) if pattern else None


def _outside_quotes(text: str) -> Iterator[tuple[int, str]]:
    """Each character outside a quoted scalar, with its index.

    A quote opens a scalar only where one may start, so the apostrophe in
    `Orla's room` is an ordinary character.
    """

    index, opens = 0, True
    while index < len(text):
        match = _quoted_at(text, index) if opens else None
        if match is not None:
            index, opens = match.end(), False
            continue
        char = text[index]
        yield index, char
        opens = char in "[{,:-" or (opens and char.isspace())
        index += 1


def _ended(text: str, *, item: bool) -> bool:
    """Whether a value is complete, so that ` #1` after it starts a remark and is no part of a name."""

    text = text[_LEAD.match(text).end() :]
    match = _quoted_at(text, 0)
    if match is not None:
        return match.end() == len(text)
    return text[:1] + text[-1:] in ("[]", "{}") or (not item and _SETTING.fullmatch(text) is not None)


def strip_comment(value: str, *, item: bool = False) -> str:
    """A value, or a `key: value` line, without its trailing comment.

    A `#` inside quotes is text. So is one written straight before a digit
    where a name goes on: `Room #4`, or a value that starts with `#4`. After a
    closed quote or bracket it starts a remark, and after a setting too:
    `rpg #1` is `rpg`. An `item` of a list is no setting, so `key #7` is a key.
    """

    value = value.strip()
    if "#" not in value:
        return value
    for index, char in _outside_quotes(value):
        if char == "#" and (index == 0 or value[index - 1].isspace()):
            before = value[:index].rstrip()
            if not value[index + 1 : index + 2].isdigit() or (before and _ended(before, item=item)):
                return before
    return value


def quoted(value: str, *, item: bool = False) -> str | None:
    """The text of a value that is one quoted scalar, a trailing comment aside; None for anything else."""

    value = strip_comment(value, item=item)
    match = _quoted_at(value, 0)
    if match is None or match.end() != len(value):
        return None
    if value[0] == "'":
        return value[1:-1].replace("''", "'")
    try:
        return str(json.loads(value, strict=False))
    except json.JSONDecodeError:
        # An escape JSON does not know, as in a hand-written "C:\Games": keep it as typed.
        return _ESCAPED.sub(r"\1", value[1:-1])


def scalar(value: str, *, item: bool = False) -> str:
    """One scalar as text: a trailing comment dropped, quotes and escapes undone; `item` for one of a list."""

    text = quoted(value, item=item)
    if text is None:
        text = strip_comment(value, item=item)
        if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTED:
            text = text[1:-1]
    return text


def bare(value: str) -> str:
    """A value that may come from Markdown, without the quotes or backticks around it; `#` is text there."""

    text = quoted(value)
    return value.strip().strip("'\"`") if text is None else text


def split_items(inner: str) -> list[str]:
    """`inner` cut at the commas outside quotes."""

    cuts = [index for index, char in _outside_quotes(inner) if char == ","]
    return [inner[start:end] for start, end in zip([0, *(cut + 1 for cut in cuts)], [*cuts, len(inner)])]


def inline_list(value: str) -> list[str] | None:
    """The non-empty items of an inline `[a, "b, c"]` list, or None when `value` is not one."""

    value = strip_comment(value)
    if not (value.startswith("[") and value.endswith("]")):
        return None
    return [text for text in (scalar(part, item=True) for part in split_items(value[1:-1])) if text.strip()]


def only_texts(value: str) -> bool:
    """Whether every item of an inline list is one text, so that the list can be written anew without a loss.

    A list or mapping inside it is more than text, and `'tis Orla, 'twas Varn` or `"Unit" #7` is no clean item.
    """

    inner = strip_comment(value)[1:-1]
    if any(char in "[]{}" for _, char in _outside_quotes(inner)):
        return False
    items = [part.strip() for part in split_items(inner)]
    return all((match := _quoted_at(item, 0)) is None or match.end() == len(item) for item in items)


def _depth(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def after_dash(line: str) -> str | None:
    """What a `- item` line holds behind its dash, a remark included; None for any other line."""

    text = line.strip()
    return text[1:].strip() if text == "-" or text.startswith(("- ", "-\t")) else None


def heads(line: str, key: str, depth: int = 0) -> bool:
    """Whether `line` is `key:` at that depth with nothing but a remark behind it, its value on the lines below."""

    start = f"{' ' * depth}{key}:"
    rest = line[len(start) :]
    return line.startswith(start) and (not rest.strip() or (rest[0].isspace() and rest.lstrip().startswith("#")))


def value_end(lines: list[str], index: int) -> int:
    """Where the value of the key on `lines[index]` ends.

    It takes the deeper lines below the key, and list items at the key's own depth. A comment that is not deeper is
    inside the value only when more of it follows; otherwise it belongs to what comes next.
    """

    depth = _depth(lines[index])
    end = index + 1
    for position in range(index + 1, len(lines)):
        line = lines[position]
        if not line.strip():
            continue
        below = _depth(line) - depth
        if below > 0 or (below == 0 and after_dash(line) is not None):
            end = position + 1
        elif not line.lstrip().startswith("#"):
            break
    return end


def block(text: str, key: str, depth: int = 0) -> str:
    """The lines below `key:` at that depth; empty when it has none, or when there is no such key."""

    lines = text.splitlines()
    index = next((index for index, line in enumerate(lines) if heads(line, key, depth)), None)
    return "" if index is None else "\n".join(lines[index + 1 : value_end(lines, index)])


def list_of(text: str, key: str, depth: int | None = None) -> list[str]:
    """The list of the first `key:` at `depth`, or at any depth: written inline, or as `- item` lines below it."""

    lines = text.splitlines()
    start = f"{' ' * (depth or 0)}{key}:"
    for index, line in enumerate(lines):
        line = line.lstrip() if depth is None else line
        if line.startswith(start):
            inline = line[len(start) :].strip()
            if inline.startswith("["):
                return inline_list(inline) or []
            below = map(after_dash, lines[index + 1 : value_end(lines, index)])
            return [scalar(item, item=True) for item in below if item is not None]
    return []
