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
from repog_runtime import RUNTIME_DIR, block_scalars, read_json, read_text, state_summary, write_json_atomic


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


def load_cards(campaign: Path, texts: dict[str, str] | None = None) -> list[Card]:
    """Every card; `texts` holds candidate texts (a commit not yet written) that replace or add files."""

    texts = texts or {}
    cards: list[Card] = []
    seen: set[str] = set()
    for folder in ENTITY_DIRS:
        directory = campaign / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.name.startswith("_"):
                continue
            relative = f"{folder}/{path.name}"
            seen.add(relative)
            cards.append(Card(relative, folder, texts.get(relative) or read_text(path)))
    for relative, text in sorted(texts.items()):
        folder = entity_folder(relative)
        if folder is not None and relative not in seen:
            cards.append(Card(relative, folder, text))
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


def _phrase(words: Iterable[str]) -> str:
    """Folded words as one string. No word holds a space, so `_phrase(name) in _phrase(text)` finds whole words
    in order, and it is one string search instead of a comparison at every word of the log."""

    return f" {' '.join(words)} "


def _log_entries(campaign: Path, pack: dict[str, Any], *, archives: bool = False) -> list[tuple[int, str, str]]:
    """(revision, receipt text, its folded words as a phrase) for each durable receipt, oldest first; with
    `archives`, the rotated logs too (each revision once)."""

    texts = []
    if archives:
        rotated = sorted(
            (campaign / "archive").glob("session_log_through_r*.md"),
            key=lambda path: int(re.search(r"(\d+)", path.stem).group(1)) if re.search(r"(\d+)", path.stem) else 0,
        )
        texts.extend(read_text(path) for path in rotated)
    texts.append(read_text(campaign / "session_log.md"))
    found: dict[int, str] = {}
    for text in texts:
        for revision, body in receipts(text):
            found.setdefault(revision, body)
    return [(revision, body, _phrase(lang_pack.words(body, pack))) for revision, body in sorted(found.items())]


def _named_after(card: "Card", entries: list[tuple[int, str, str]], since: int = -1) -> int:
    """How many receipts after revision `since` wrote the card or named it."""

    names = [_phrase(name) for name in card.names]
    return sum(
        1
        for revision, text, words in entries
        if revision > since and (card.path in text or any(name in words for name in names))
    )


class Reading:
    """The cards with their name forms and the log's receipts, read once for every count that needs both."""

    def __init__(self, campaign: Path, texts: dict[str, str] | None = None, cards: list[Card] | None = None) -> None:
        self.campaign = Path(campaign)
        self.pack = _pack(self.campaign)
        self.player = state_summary(self.campaign).get("player_name") or ""
        self.cards = load_cards(self.campaign, texts) if cards is None else cards
        _name_forms(self.cards, self.pack, self.player)
        self.entries = _log_entries(self.campaign, self.pack)


def activity(campaign: Path, cards: list[Card] | None = None, reading: Reading | None = None) -> dict[str, dict[str, Any]]:
    """Per card path: its refresh revision, the later durable revisions that wrote it or named it, and
    whether the session log starts after the refresh (so the count is a lower bound)."""

    reading = reading or Reading(campaign, cards=cards)
    cards, entries = reading.cards, reading.entries
    first = min((revision for revision, _, _ in entries), default=None)
    result: dict[str, dict[str, Any]] = {}
    for card in cards:
        since = card.refreshed or 0
        count = _named_after(card, entries, since)
        result[card.path] = {
            "title": card.title,
            "refreshed": card.refreshed,
            "count": count,
            "partial": first is not None and since < first - 1,
            "tier": card.tier,
            "raised": raised_tier(card.text),
        }
    return result


def due_cards(campaign: Path, cards: list[Card] | None = None, reading: Reading | None = None) -> list[dict[str, Any]]:
    """Cards whose count of later revisions reached the campaign's threshold, most behind first.

    Any tier counts: a T1 card that play keeps writing or naming is in use,
    whatever its tier says."""

    threshold = refresh_after(Path(campaign))
    found = [
        {"path": path, **info}
        for path, info in activity(Path(campaign), cards, reading).items()
        if (threshold > 0 and info["count"] >= threshold) or info["raised"]
    ]
    return sorted(found, key=lambda item: (not item["raised"], -item["count"], item["path"]))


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


# ---------------------------------------------------------------------------
# Tiers follow the play
# ---------------------------------------------------------------------------

# Durable revisions over the whole campaign (rotated logs included) that wrote
# a card or named its entity: at this many a T1 card becomes T2, and a T2 card
# T3. A card the play keeps returning to is supporting, then major, whatever
# tier it was given when it first appeared.
PROMOTE_AT = {1: 15, 2: 50}
TIER_LINE_RE = re.compile(r"(?mi)^(Tier:[ \t]*)T([123])\b.*$")
RAISED_LABEL = "Tier raised"
RAISED_RE = re.compile(r"(?mi)^Tier raised:[ \t]*(.*?)[ \t]*$\n?")
LEDGER_TIER_RE = re.compile(r"\|\s*T[0-3]\s*\|")
TIER_NEEDS = {
    "characters": "Power Band, every Agency Card field, Core, Stats, Distinct Appearance, Depth",
    "places": "Core, Now, Presence Logic, Baseline Routine, Sensory Identity, Spatial And Visual Description",
    "factions": "Stable Capability, member stats, Representative Face, Key Places, Resources",
}


def raised_tier(text: str) -> str:
    """The `Tier raised:` line of a card the writer promoted and nobody has refreshed since, or ""."""

    match = RAISED_RE.search(text)
    return match.group(1).strip() if match else ""


def lifetime_counts(campaign: Path, cards: list[Card] | None = None) -> dict[str, int]:
    """Per card: durable revisions over the whole campaign that wrote it or named it."""

    campaign = Path(campaign)
    cards = load_cards(campaign) if cards is None else cards
    pack = _pack(campaign)
    _name_forms(cards, pack, state_summary(campaign).get("player_name") or "")
    entries = _log_entries(campaign, pack, archives=True)
    return {card.path: _named_after(card, entries) for card in cards}


def promotions(campaign: Path, cards: list[Card] | None = None) -> list[dict[str, Any]]:
    """Cards whose lifetime count reached the next tier's threshold: (path, title, from, to, count)."""

    campaign = Path(campaign)
    cards = load_cards(campaign) if cards is None else cards
    counts = lifetime_counts(campaign, cards)
    found = []
    for card in cards:
        if card.tier not in PROMOTE_AT:
            continue
        target = card.tier
        while target in PROMOTE_AT and counts.get(card.path, 0) >= PROMOTE_AT[target]:
            target += 1
        if target > card.tier:
            found.append({"path": card.path, "title": card.title, "from": card.tier, "to": target, "count": counts[card.path]})
    return found


def promote_text(text: str, folder: str, *, to: int, count: int, revision: int, when: str = "") -> str:
    """The card raised to tier `to`: its Tier line, a `Tier raised:` line until it is refreshed, and the old
    tier in `## History`."""

    match = TIER_LINE_RE.search(text)
    if match is None:
        return text
    old = match.group(2)
    newline = _newline(text)
    raised = (
        f"{RAISED_LABEL}: T{old} → T{to} at r{revision} ({count} durable revisions name it); fill what a "
        f"T{to} card needs ({TIER_NEEDS.get(folder, 'its live sections')}), then list it in card_refresh"
    )
    text = text[: match.start()] + f"{match.group(1)}T{to}" + newline + newline + raised + text[match.end() :]
    return add_history(text, [f"Tier: T{old}"], revision=revision, when=when)


def clear_raised(text: str) -> str:
    """The card without its `Tier raised:` line (and the blank line it leaves), once it is refreshed."""

    match = RAISED_RE.search(text)
    if match is None:
        return text
    start, end = match.start(), match.end()
    newline = _newline(text)
    if text[start - len(newline) * 2 : start] == newline * 2:
        start -= len(newline)
    return text[:start] + text[end:]


def promote_ledger(text: str, card_title: str, card_path: str, to: int) -> str:
    """The creation ledger with the card's line set to tier `to` (the line naming its title or its path)."""

    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if not line.lstrip().startswith("-") or "|" not in line:
            continue
        first = line.split("|", 1)[0].strip().lstrip("-").strip().strip("`").strip()
        if first == card_title or f"| {card_path} |" in line or f"|{card_path}|" in line:
            lines[index] = LEDGER_TIER_RE.sub(f"| T{to} |", line, count=1)
            break
    return "".join(lines)


# ---------------------------------------------------------------------------
# Rows in relationship_map.md and active_cast.md
# ---------------------------------------------------------------------------

ROW_FILES = ("relationship_map.md", "active_cast.md")
DIGITS_RE = re.compile(r"\d+")


def _cell(header: list[str], row: list[str], name: str) -> str:
    lowered = [cell.strip().casefold() for cell in header]
    if name not in lowered:
        return ""
    position = lowered.index(name)
    return row[position].strip() if position < len(row) else ""


def table_rows(
    campaign: Path, texts: dict[str, str] | None = None, reading: Reading | None = None
) -> list[dict[str, Any]]:
    """Every row of the two tables: file, key (what set_cells takes), label, revision, the name groups a
    receipt must all name to count for it, and the cards it belongs to."""

    campaign = Path(campaign)
    texts = texts or {}
    reading = reading or Reading(campaign, texts)
    pack, cards, player = reading.pack, reading.cards, reading.player
    index: dict[tuple[str, ...], Card] = {}
    for card in cards:
        if card.folder == "characters":
            for form in card.names:
                index.setdefault(form, card)
    player_words = tuple(lang_pack.words(player, pack))

    def resolve(cell: str) -> tuple[list[tuple[str, ...]], Card | None, bool]:
        words = tuple(lang_pack.words(re.split(r"\s*[(\[]", cell, maxsplit=1)[0], pack))
        card = index.get(words)
        is_player = bool(words) and (words == player_words or (len(words) == 1 and words[0] in player_words))
        names = card.names if card is not None else ([words] if words else [])
        return names, card, is_player

    found: list[dict[str, Any]] = []
    for relative in ROW_FILES:
        text = texts.get(relative)
        if text is None:
            text = read_text(campaign / relative)
        header, data = owner_ops.table_rows(text)
        if not header:
            continue
        for row in data:
            first = row[0].strip() if row else ""
            if not first or first.casefold().startswith("example"):
                continue
            match = DIGITS_RE.search(_cell(header, row, "revision"))
            revision = int(match.group(0)) if match else 0
            if relative == "active_cast.md":
                names, card, _ = resolve(first)
                found.append({"path": relative, "key": first, "label": first, "revision": revision,
                              "groups": [names] if names else [], "cards": [card.path] if card else []})
                continue
            a, direction, b = first, _cell(header, row, "direction"), _cell(header, row, "to")
            a_names, a_card, a_player = resolve(a)
            b_names, b_card, b_player = resolve(b)
            groups = [b_names] if a_player else [a_names] if b_player else [a_names, b_names]
            found.append({"path": relative, "key": [a, direction, b], "label": f"{a} {direction} {b}",
                          "revision": revision, "groups": [group for group in groups if group],
                          "cards": [card.path for card in (a_card, b_card) if card is not None]})
    return found


def due_rows(
    campaign: Path, texts: dict[str, str] | None = None, reading: Reading | None = None
) -> list[dict[str, Any]]:
    """Rows that `runtime.card_refresh_after` later durable revisions named (both people, or the one who is
    not the player character) since the row's `Revision`: they no longer say what is true."""

    campaign = Path(campaign)
    threshold = refresh_after(campaign)
    if threshold <= 0:
        return []
    reading = reading or Reading(campaign, texts)
    entries = reading.entries
    found = []
    for row in table_rows(campaign, texts, reading):
        if not row["groups"]:
            continue
        groups = [[_phrase(name) for name in group] for group in row["groups"]]
        count = sum(
            1
            for revision, _, words in entries
            if revision > row["revision"] and all(any(name in words for name in group) for group in groups)
        )
        if count >= threshold:
            found.append({**row, "count": count})
    return found


# ---------------------------------------------------------------------------
# Where places are
# ---------------------------------------------------------------------------

PLACE_FIELDS = {"characters": ("Home",), "places": ("Region or parent place",)}


def place_conflicts(campaign: Path, texts: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """A Home or a parent-place field that names two places the place cards keep apart.

    Place cards own geography: a place's `Region or parent place` says where it
    is. When one field names two places and neither card puts one inside the
    other, at least one of the two statements is wrong, and the place cards say
    which.
    """

    campaign = Path(campaign)
    pack = _pack(campaign)
    cards = load_cards(campaign, texts)
    places = [card for card in cards if card.folder == "places"]
    forms = {
        card.path: [form for form in dict.fromkeys(
            [tuple(lang_pack.words(card.title, pack)), *(tuple(lang_pack.words(alias, pack)) for alias in _aliases(card.text))]
        ) if form]
        for card in places
    }
    phrases = {path: [_phrase(form) for form in names] for path, names in forms.items()}
    region = {card.path: _fields(_sections(card.text).get("Core", [])).get("Region or parent place", "") for card in places}

    def named(text: str) -> list[Card]:
        words = _phrase(lang_pack.words(text, pack))
        hits = [card for card in places if any(name in words for name in phrases[card.path])]
        # A shorter name inside a longer one ("Kadıköy" in "Kadıköy Barlar Sokağı") is not a second place.
        longest = {card.path: max(len(form) for form in forms[card.path] if _phrase(form) in words) for card in hits}
        return [card for card in hits if not any(
            other is not card and longest[other.path] > longest[card.path]
            and any(name in other_name for other_name in phrases[other.path] for name in phrases[card.path])
            for other in hits
        )]

    def inside(child: Card, parent: Card, depth: int = 0) -> bool:
        if depth > 6:
            return False
        holders = named(region.get(child.path, ""))
        return any(holder is parent or inside(holder, parent, depth + 1) for holder in holders if holder is not child)

    found: list[dict[str, Any]] = []
    for card in cards:
        for field in PLACE_FIELDS.get(card.folder, ()):
            value = _fields(_sections(card.text).get("Core", [])).get(field, "")
            hits = [hit for hit in named(value) if hit is not card]
            for index, first in enumerate(hits):
                for second in hits[index + 1 :]:
                    if inside(first, second) or inside(second, first):
                        continue
                    found.append({
                        "path": card.path, "title": card.title, "field": field, "value": value,
                        "places": [(first.title, first.path, region.get(first.path, "")),
                                   (second.title, second.path, region.get(second.path, ""))],
                    })
    return found


# ---------------------------------------------------------------------------
# The scene frame in current_state.yaml
# ---------------------------------------------------------------------------

# The fields that describe the scene as a whole. While a scene holds, a commit
# moves only `resume_anchor`; these wait for a scene change or a checkpoint.
# When no commit sets them for long, they describe a scene that ended long ago.
FRAME_KEYS = (
    "current_scene.title",
    "current_scene.summary",
    "scene_frame.ongoing_process",
    "scene_frame.last_causal_beat",
    "scene_frame.pending_consequences",
)
FRAME_FILE = "frame_stamp.json"
FRAME_STALE_FACTOR = 3  # times runtime.card_refresh_after


def frame_changed(old_state: str, new_state: str) -> bool:
    """True when a commit set any scene-frame field to something new."""

    return any(owner_ops.key_block(old_state, key) != owner_ops.key_block(new_state, key) for key in FRAME_KEYS)


def record_frame(campaign: Path, revision: int) -> None:
    write_json_atomic(Path(campaign) / RUNTIME_DIR / FRAME_FILE, {"revision": int(revision)})


def frame_revision(campaign: Path) -> int | None:
    data = read_json(Path(campaign) / RUNTIME_DIR / FRAME_FILE, None)
    value = data.get("revision") if isinstance(data, dict) else None
    return value if isinstance(value, int) else None


def frame_stale(campaign: Path) -> dict[str, Any] | None:
    """{"since", "behind"} when the scene-frame fields were last set long ago (or never since 0.6.1), else None."""

    campaign = Path(campaign)
    threshold = refresh_after(campaign) * FRAME_STALE_FACTOR
    current = state_summary(campaign).get("revision") or 0
    if threshold <= 0 or current <= 0:
        return None
    since = frame_revision(campaign)
    behind = current - (since or 0)
    return {"since": since, "behind": behind} if behind >= threshold else None
