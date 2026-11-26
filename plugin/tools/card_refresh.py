"""Living cards: entity notes that say what is true now, and keep what no longer is.

A character, place, or faction note (a "card") has live sections that must
describe the present: `## Core` (status, role, home), `## Now`, the Agency
Card (local role, routine, current task), how the person stands toward the
player character, who runs a place and who is usually there. Its other
sections are background written when the card was made: depth, appearance,
voice. Play mostly appends `## Now` lines, so without care the live sections
keep describing the opening of the campaign. After a context compaction the
GM reads those cards again and takes the old values for the present.

This module keeps the two apart, without judging what a card says:

- `supersede` compares a card before and after a commit and writes every live
  value the commit replaced into `## History` as an `until rN` line, so an old
  value is never lost and never passes for a current one;
- `stamp_refresh` sets the `Card refreshed: N` line when a commit (or a
  curator) declares that the GM rewrote the live sections to the present;
- `due_cards` counts, from the `session_log.md` receipts, the durable
  revisions after that stamp which wrote the card or named its entity, and
  lists the cards whose count reached `play_profile.yaml`
  `runtime.card_refresh_after` (default 8; 0 turns the count off).

It is semantic-free: it compares text, counts receipts, and names names.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

import lang_pack
import owner_ops
from repog_runtime import block_scalars, read_text, state_summary


ENTITY_DIRS = ("characters", "places", "factions")
NOW = "Now"
HISTORY = "History"
# Sections that must describe the present. `## Now` is handled on its own:
# appended lines are new, removed ones are superseded.
LIVE_SECTIONS: dict[str, tuple[str, ...]] = {
    "characters": (
        "Core",
        "At-The-Table Agency Card",
        "Offscreen Trajectory",
        "Represents",
        "Default Posture",
        "Earned Disposition Changes",
        "Public Face",
        "Key Info, If Any",
        "Dialogue Boundaries",
        "Private Motive",
        "Leverage And Vulnerability",
        "Relationship Behavior And References",
        "Last Meaningful Interaction",
        "GM Use",
    ),
    "places": (
        "Core",
        "Represents",
        "Presence Logic",
        "People Usually Present",
        "Baseline Routine",
        "Ordinary NPC Activity",
        "Disruption",
        "Current Changes",
        "Reaction Point",
    ),
    "factions": (
        "Representative Face",
        "Key Places",
        "Resources",
        "Rivals And Dependencies",
        "Public Mask",
        "Current World Domain Reference",
        "Player Relationship Posture And References",
    ),
}
# Fields a card changes all the time on purpose; their old value is not news.
QUIET_FIELDS = frozenset({"last evaluation id", "visual status", "image file"})
REFRESH_LABEL = "Card refreshed"
REFRESH_RE = re.compile(r"(?mi)^Card refreshed:[ \t]*(\d*)[ \t]*$")
HEADER_RE = re.compile(r"(?i)^(?:Tier|First appeared|Linked elements|Power Band|Card refreshed):")
FIELD_RE = re.compile(r"^ ?[-*+][ \t]+([^:\n]{1,80}?)[ \t]*:[ \t]*(.*?)[ \t]*$")
BULLET_RE = re.compile(r"^[-*+][ \t]+")
TITLE_RE = re.compile(r"(?m)^#[ \t]+(.+?)[ \t]*#*[ \t]*$")
TIER_RE = re.compile(r"(?mi)^[ \t]*(?:[-*+][ \t]+)?Tier[ \t]*:[ \t]*T([123])\b")
RECEIPT_RE = re.compile(r"(?m)^###[ \t]+Durable Revision[ \t]+(\d+)[ \t]*$")
NEXT_HEADING_RE = re.compile(r"(?m)^#{1,3}[ \t]")
HISTORY_NOTE = "<!-- No longer true: each line held until the revision it names. The sections above say what is true now. -->"
HISTORY_MAX_ENTRIES = 16
ENTRY_CHARS = 220
WHEN_CHARS = 40
DEFAULT_REFRESH_AFTER = 8
MAX_REFRESH_AFTER = 200


# ---------------------------------------------------------------------------
# Card text
# ---------------------------------------------------------------------------


def entity_folder(relative: str) -> str | None:
    """`characters`, `places`, or `factions` for a card path; None for anything else (templates included)."""

    parts = PurePosixPath(relative).parts
    if len(parts) != 2 or parts[0] not in ENTITY_DIRS or not parts[1].endswith(".md") or parts[1].startswith("_"):
        return None
    return parts[0]


def refreshed_revision(text: str) -> int | None:
    """The `Card refreshed: N` revision, or None when the card has no stamp."""

    match = REFRESH_RE.search(text)
    return int(match.group(1)) if match and match.group(1) else None


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def stamp_refresh(text: str, revision: int) -> str:
    """Set the `Card refreshed:` line, adding it after the card's header lines when missing."""

    match = REFRESH_RE.search(text)
    if match is not None:
        return text[: match.start()] + f"{REFRESH_LABEL}: {revision}" + text[match.end() :]
    newline = _newline(text)
    lines = text.splitlines(keepends=True)
    first_section = next(
        (index for index, _, level in _heading_rows(lines) if level == 2),
        len(lines),
    )
    anchor = None
    for index in range(first_section):
        if HEADER_RE.match(lines[index]):
            anchor = index
    if anchor is None:
        anchor = next((index for index, line in enumerate(lines[:first_section]) if line.startswith("# ")), None)
    stamp = [newline, f"{REFRESH_LABEL}: {revision}{newline}"]
    if anchor is None:
        return f"{REFRESH_LABEL}: {revision}{newline}{newline}" + text
    if not lines[anchor].endswith(("\n", "\r")):
        lines[anchor] += newline
    lines[anchor + 1 : anchor + 1] = stamp
    return "".join(lines)


def _heading_rows(lines: list[str]) -> list[tuple[int, str, int]]:
    return [(index, title, level) for index, level, title in owner_ops._headings(lines)]


def _sections(text: str) -> dict[str, list[str]]:
    """Level-2 section title -> visible body lines; a title used twice is left out (it cannot be compared)."""

    lines = text.splitlines()
    hidden = owner_ops._comment_mask(lines)
    rows = _heading_rows(lines)
    found: dict[str, list[str]] = {}
    repeated: set[str] = set()
    for position, (index, title, level) in enumerate(rows):
        if level != 2:
            continue
        end = next((row[0] for row in rows[position + 1 :] if row[2] <= 2), len(lines))
        body = [line for offset, line in enumerate(lines[index + 1 : end], start=index + 1) if not hidden[offset]]
        if title in found:
            repeated.add(title)
        found[title] = body
    for title in repeated:
        del found[title]
    return found


def _fields(body: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in body:
        match = FIELD_RE.match(line)
        if match and match.group(1).strip() not in fields:
            fields[match.group(1).strip()] = match.group(2).strip()
    return fields


def _prose(body: list[str]) -> str:
    return " ".join(BULLET_RE.sub("", line.strip()) for line in body if line.strip())


def _items(body: list[str]) -> list[str]:
    """`## Now` entries: each bullet with its continuation lines, each paragraph as one."""

    items: list[str] = []
    current: list[str] = []
    for line in body:
        stripped = line.strip()
        if not stripped:
            if current:
                items.append(" ".join(current))
                current = []
            continue
        if BULLET_RE.match(stripped) and not line.startswith((" ", "\t")):
            if current:
                items.append(" ".join(current))
            current = [BULLET_RE.sub("", stripped)]
        else:
            current.append(stripped)
    if current:
        items.append(" ".join(current))
    return [item for item in items if item]


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _kept(old: str, new: str) -> bool:
    """True when the new text still says the old value: unchanged, extended, or with a clause inserted
    between its own clauses (`;`-separated parts, each still present)."""

    old, new = _norm(old), _norm(new)
    if not old or old == new or old in new:
        return True
    parts = [part.strip(" .") for part in old.split(";") if part.strip(" .")]
    return len(parts) > 1 and all(part in new for part in parts)


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit // 2 else cut).rstrip(" ,;:") + "…"


def superseded(old_text: str, new_text: str, folder: str) -> list[str]:
    """What the new card no longer says that the old card's live sections did, oldest section first."""

    old_map, new_map = _sections(old_text), _sections(new_text)
    history = _norm(" ".join(new_map.get(HISTORY, [])))
    entries: list[str] = []

    def add(entry: str, value: str) -> None:
        if _norm(value) and _norm(value) not in history:
            entries.append(entry)

    for title in LIVE_SECTIONS.get(folder, ()):
        old_body = old_map.get(title)
        if not old_body:
            continue
        new_body = new_map.get(title, [])
        old_fields = _fields(old_body)
        if old_fields:
            new_fields = _fields(new_body)
            for label, value in old_fields.items():
                if not value or label.casefold() in QUIET_FIELDS or _kept(value, new_fields.get(label, "")):
                    continue
                add(f"{label}: {value}" if title == "Core" else f"{title} · {label}: {value}", value)
            continue
        old_prose = _prose(old_body)
        if old_prose and not _kept(old_prose, _prose(new_body)):
            add(f"{title}: {old_prose}", old_prose)
    new_now = _norm(_prose(new_map.get(NOW, [])))
    for item in _items(old_map.get(NOW, [])):
        if _norm(item) not in new_now:
            add(f"{NOW}: {item}", item)
    return entries


def add_history(text: str, entries: Iterable[str], *, revision: int, when: str = "") -> str:
    """Append `- until rN (when): entry` lines to `## History`, creating it after `## Now` (or at the end)."""

    entries = [entry for entry in entries if entry.strip()]
    if not entries:
        return text
    newline = _newline(text)
    when = _clip(when, WHEN_CHARS) if when else ""
    stamp = f"until r{revision}" + (f" ({when})" if when else "")
    block = [f"- {stamp}: {_clip(entry, ENTRY_CHARS)}{newline}" for entry in entries]
    lines = text.splitlines(keepends=True)
    history = owner_ops._section_bounds(lines, HISTORY)
    if history is not None:
        insert_at = owner_ops._last_content(lines, history[0] + 1, history[1])
        if insert_at == history[0] + 1:
            block = [newline] + block
        owner_ops._ensure_line_break(lines, insert_at, newline)
        lines[insert_at:insert_at] = block
        return "".join(lines)
    now = owner_ops._section_bounds(lines, NOW)
    end = now[1] if now is not None else len(lines)
    insert_at = owner_ops._last_content(lines, 0, end)
    owner_ops._ensure_line_break(lines, insert_at, newline)
    section = [newline, f"## {HISTORY}{newline}", newline, HISTORY_NOTE + newline, newline] + block
    # Blank lines after the insertion point already separate the next heading.
    if insert_at < len(lines) and lines[insert_at].strip():
        section.append(newline)
    lines[insert_at:insert_at] = section
    return "".join(lines)


def trim_history(text: str, limit: int = HISTORY_MAX_ENTRIES) -> tuple[str, int]:
    """Keep the newest `limit` `## History` entries (an entry is a top-level bullet and its lines)."""

    lines = text.splitlines(keepends=True)
    bounds = owner_ops._section_bounds(lines, HISTORY)
    if bounds is None:
        return text, 0
    start, end = bounds[0] + 1, bounds[1]
    hidden = owner_ops._comment_mask(lines)
    heads = [index for index in range(start, end) if not hidden[index] and BULLET_RE.match(lines[index])]
    excess = len(heads) - limit
    if excess <= 0:
        return text, 0
    cut_end = heads[excess]
    del lines[heads[0] : cut_end]
    return "".join(lines), excess


def supersede(old_text: str, new_text: str, folder: str, *, revision: int, when: str = "") -> tuple[str, int]:
    """The new card with the live values it replaced kept in `## History`; returns (text, entries added)."""

    entries = superseded(old_text, new_text, folder)
    if not entries:
        return new_text, 0
    return add_history(new_text, entries, revision=revision, when=when), len(entries)


# ---------------------------------------------------------------------------
# Which cards fell behind the play
# ---------------------------------------------------------------------------


def refresh_after(campaign: Path) -> int:
    """`play_profile.yaml` `runtime.card_refresh_after`; DEFAULT_REFRESH_AFTER when unset or invalid; 0 = off."""

    value = block_scalars(read_text(campaign / "play_profile.yaml"), "runtime").get("card_refresh_after", "")
    try:
        number = int(str(value).strip())
    except ValueError:
        return DEFAULT_REFRESH_AFTER
    return number if 0 <= number <= MAX_REFRESH_AFTER else DEFAULT_REFRESH_AFTER


def _pack(campaign: Path) -> dict[str, Any]:
    code = block_scalars(read_text(campaign / "play_profile.yaml"), "narration").get("language", "")
    return lang_pack.load_pack(lang_pack.normalize_code(code))


def receipts(log_text: str) -> list[tuple[int, str]]:
    """(revision, text) for every `### Durable Revision N` entry of a session log."""

    found: list[tuple[int, str]] = []
    matches = list(RECEIPT_RE.finditer(log_text))
    for match in matches:
        body_start = match.end()
        following = NEXT_HEADING_RE.search(log_text, body_start)
        found.append((int(match.group(1)), log_text[body_start : following.start() if following else len(log_text)]))
    return found


def _aliases(text: str) -> list[str]:
    core = _sections(text).get("Core", [])
    raw = _fields(core).get("Aliases", "")
    return [part.strip().strip("\"'`") for part in re.split(r"[,;]", raw) if part.strip().strip("\"'`")]


class Card:
    __slots__ = ("path", "folder", "title", "text", "names", "refreshed", "tier")

    def __init__(self, path: str, folder: str, text: str) -> None:
        self.path = path
        self.folder = folder
        self.text = text
        match = TITLE_RE.search(text)
        self.title = " ".join(match.group(1).split()) if match else PurePosixPath(path).stem.replace("_", " ")
        self.names: list[tuple[str, ...]] = []
        self.refreshed = refreshed_revision(text)
        tier = TIER_RE.search(text)
        self.tier = int(tier.group(1)) if tier else 0


def load_cards(campaign: Path) -> list[Card]:
    cards: list[Card] = []
    for folder in ENTITY_DIRS:
        directory = campaign / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.name.startswith("_"):
                continue
            cards.append(Card(f"{folder}/{path.name}", folder, read_text(path)))
    return cards


def _name_forms(cards: list[Card], pack: dict[str, Any], player: str) -> None:
    """Each card's folded name forms: title, aliases, and a character's unique given name."""

    player_words = set(lang_pack.words(player, pack))
    firsts: dict[str, int] = {}
    titles = {card.path: tuple(lang_pack.words(card.title, pack)) for card in cards}
    for card in cards:
        words = titles[card.path]
        if card.folder == "characters" and len(words) > 1:
            firsts[words[0]] = firsts.get(words[0], 0) + 1
    for card in cards:
        forms = [titles[card.path], *(tuple(lang_pack.words(alias, pack)) for alias in _aliases(card.text))]
        words = titles[card.path]
        if (
            card.folder == "characters"
            and len(words) > 1
            and len(words[0]) >= 3
            and firsts.get(words[0]) == 1
            and words[0] not in player_words
        ):
            forms.append((words[0],))
        card.names = [form for form in dict.fromkeys(forms) if form]


def _contains(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    size = len(needle)
    return any(haystack[index : index + size] == needle for index in range(len(haystack) - size + 1))


def activity(campaign: Path, cards: list[Card] | None = None) -> dict[str, dict[str, Any]]:
    """Per card path: its refresh revision, the later durable revisions that wrote it or named it, and
    whether the session log starts after the refresh (so the count is a lower bound)."""

    campaign = Path(campaign)
    cards = load_cards(campaign) if cards is None else cards
    pack = _pack(campaign)
    _name_forms(cards, pack, state_summary(campaign).get("player_name") or "")
    entries = [(revision, text, tuple(lang_pack.words(text, pack))) for revision, text in receipts(read_text(campaign / "session_log.md"))]
    first = min((revision for revision, _, _ in entries), default=None)
    result: dict[str, dict[str, Any]] = {}
    for card in cards:
        since = card.refreshed or 0
        count = 0
        for revision, text, words in entries:
            if revision <= since:
                continue
            if card.path in text or any(_contains(words, name) for name in card.names):
                count += 1
        result[card.path] = {
            "title": card.title,
            "refreshed": card.refreshed,
            "count": count,
            "partial": first is not None and since < first - 1,
            "tier": card.tier,
        }
    return result


def due_cards(campaign: Path, cards: list[Card] | None = None) -> list[dict[str, Any]]:
    """Cards whose count of later revisions reached the campaign's threshold, most behind first.

    Any tier counts: a T1 card that play keeps writing or naming is in use,
    whatever its tier says."""

    threshold = refresh_after(Path(campaign))
    if threshold <= 0:
        return []
    found = [
        {"path": path, **info}
        for path, info in activity(Path(campaign), cards).items()
        if info["count"] >= threshold
    ]
    return sorted(found, key=lambda item: (-item["count"], item["path"]))


def hot_paths(campaign: Path, cards: list[Card] | None = None) -> set[str]:
    """Cards of the people present and of the scene's place: a curator cannot refresh them while play
    keeps writing them, so a distill refreshes them itself."""

    campaign = Path(campaign)
    cards = load_cards(campaign) if cards is None else cards
    summary = state_summary(campaign)
    pack = _pack(campaign)
    wanted = [summary.get("location") or "", *(summary.get("present_npcs") or [])]
    found: set[str] = set()
    for raw in wanted:
        name = tuple(lang_pack.words(re.split(r"\s*[(\[,;]", raw, maxsplit=1)[0], pack))
        if not name:
            continue
        for card in cards:
            forms = [tuple(lang_pack.words(card.title, pack)), tuple(lang_pack.words(PurePosixPath(card.path).stem.replace("_", " "), pack))]
            forms.extend(tuple(lang_pack.words(alias, pack)) for alias in _aliases(card.text))
            if name in forms:
                found.add(card.path)
    return found


def live_titles(folder: str) -> str:
    """The live section titles of one kind of card, for messages."""

    return ", ".join((*LIVE_SECTIONS.get(folder, ())[:1], NOW, *LIVE_SECTIONS.get(folder, ())[1:]))
