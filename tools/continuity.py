"""Continuity audit: the records checked against each other and against the play, at boundaries.

A long campaign tells the same fact twice: a father dies in a bakery in one
scene and in a shipyard forty scenes later; a house moves to another district
in a correction. Neither the Player nor the GM can be expected to remember
which came first. Every `runtime.continuity_audit_every` revisions (default 40,
0 turns it off) the capsule asks for an audit: the GM builds a packet here and
launches the read-only `repog-continuity-auditor` agent in the background. The
agent reads the cards, tables, knowledge, and session log, and writes one file
of findings under `campaign/.repog-runtime/continuity/`: each a contradiction,
the statements and their sources, which one is canon by the precedence rule
below, and the fix.

The capsule lists the open findings; a full distill must close the oldest ones
(`continuity` in its payload: fixed, with a change to one of the finding's
files, or not a conflict, with a reason), and the writer records each ruling in
the session log. Precedence, the same for the agent and the GM:

1. A recorded deliberate change wins when it is about that very fact: a
   correction or Player ruling in a receipt, or a directive, that names it. A
   detail a correction mentions in passing is not a ruling.
2. Otherwise the owner wins over a mention elsewhere: place cards say where
   places are, a person's card says their own past, knowledge_boundaries.md
   says who knows what, relationship_map.md how people stand.
3. Between statements of equal standing, the earlier established one wins.
4. Nobody asks the Player to remember.

This module is semantic-free: it builds the packet, reads the findings, and
tracks which are closed. It never decides what is true.

CLI:
    python tools/continuity.py packet <campaign>
    python tools/continuity.py status <campaign>
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterable

import edition
from file_transaction import same_file_key
from repog_runtime import (
    RUNTIME_DIR,
    block_scalars,
    read_json,
    read_text,
    records_language,
    state_summary,
    write_json_atomic,
)


AUDIT_DIR = "continuity"
ISSUED_FILE = "continuity_issued.json"
CLOSED_FILE = "continuity_closed.json"
DEFAULT_EVERY = 40
MAX_EVERY = 1000
ISSUE_TTL_SECONDS = 20 * 60
MAX_FINDINGS = 12
CLOSE_PER_DISTILL = 4  # a full distill closes at least this many open findings (or all, when fewer)
# fixed: a record was changed to the canon (in this distill, or by any commit since the audit wrote the
# finding, such as a checkpoint for current_state.yaml); ruled: the owner already says the canon and only a
# past telling (a receipt or a reply) differs, so the ruling itself is the fix; not_a_conflict: both hold.
RESOLUTIONS = ("fixed", "ruled", "not_a_conflict")
AUDIT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
PRECEDENCE = (
    "1. A recorded deliberate change wins when it is about that very fact: a correction or Player ruling in a "
    "receipt, or a directive, that names it; a detail a correction mentions in passing is not a ruling. "
    "2. Otherwise the owner wins over a mention elsewhere: place cards say where places are, a person's card "
    "says their own past, knowledge_boundaries.md says who knows what, relationship_map.md how people stand, "
    "current_state.yaml the scene. 3. Between statements of equal standing, the earlier established one wins. "
    "4. Nobody asks the Player to remember."
)


def every(campaign: Path) -> int:
    value = block_scalars(read_text(campaign / "play_profile.yaml"), "runtime").get("continuity_audit_every", "")
    try:
        number = int(str(value).strip())
    except ValueError:
        return DEFAULT_EVERY
    return number if 0 <= number <= MAX_EVERY else DEFAULT_EVERY


def _runtime(campaign: Path) -> Path:
    return campaign / RUNTIME_DIR


def _issued(campaign: Path) -> list[dict[str, Any]]:
    data = read_json(_runtime(campaign) / ISSUED_FILE, {})
    items = data.get("audits") if isinstance(data, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _closed(campaign: Path) -> dict[str, dict[str, Any]]:
    data = read_json(_runtime(campaign) / CLOSED_FILE, {})
    items = data.get("closed") if isinstance(data, dict) else None
    return {str(item.get("id")): item for item in items if isinstance(item, dict)} if isinstance(items, list) else {}


def _text(value: Any) -> str:
    """One line of text from a findings file. A model wrote it, so anything may stand there, half an emoji too."""

    return "" if value is None else " ".join(str(value).encode("utf-8", "replace").decode("utf-8").split())


def _files(campaign: Path, value: Any) -> list[str]:
    """The campaign-relative files a finding names, also where it writes them whole, or one without a list."""

    found = []
    for item in [value] if isinstance(value, str) else value if isinstance(value, list) else []:
        path = Path(_text(item).replace("\\", "/")) if isinstance(item, str) else None
        if path is not None and path.name:
            base = next((base for base in (campaign.resolve(), Path(campaign.name)) if path.is_relative_to(base)), Path())
            found.append(path.relative_to(base).as_posix())
    return found


def staged_audits(campaign: Path) -> list[dict[str, Any]]:
    """Every findings file the auditor wrote, oldest first; unreadable files are skipped."""

    folder = _runtime(campaign) / AUDIT_DIR
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = read_json(path, None)
        if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
            continue
        audit_id = _text(data.get("audit_id") or path.stem)
        found.append({"audit_id": audit_id, "base_revision": data.get("base_revision"), "findings": data["findings"],
                      "mtime": path.stat().st_mtime})
    return sorted(found, key=lambda item: item["mtime"])


def open_findings(campaign: Path) -> list[dict[str, Any]]:
    """Findings not yet closed by a distill, oldest audit first; each id is `<audit_id>:<finding id>`."""

    closed = _closed(Path(campaign))
    found = []
    named: set[str] = set()
    for audit in staged_audits(Path(campaign)):
        for position, item in enumerate(audit["findings"][:MAX_FINDINGS]):
            if not isinstance(item, dict):
                continue
            said = {key: _text(item.get(key)) for key in ("issue", "canonical", "fix")}
            if not any(said.values()):
                continue
            finding_id = f"{audit['audit_id']}:{_text(item.get('id')) or position + 1}"
            if finding_id in named:  # two findings under one id would be closed as one
                finding_id += f"-{position + 1}"
            named.add(finding_id)
            if finding_id in closed:
                continue
            found.append({
                "id": finding_id,
                "paths": _files(Path(campaign), item.get("paths")),
                **said,
                "staged_at": audit["mtime"],
            })
    return found


def last_audit_revision(campaign: Path) -> int:
    revisions = [item.get("base_revision") for item in (*_issued(campaign), *staged_audits(campaign))]
    return max((value for value in revisions if isinstance(value, int)), default=0)


def running(campaign: Path, *, now: float | None = None) -> str | None:
    """The audit id of a packet issued within the TTL whose findings file has not arrived."""

    now = time.time() if now is None else now
    staged = {audit["audit_id"] for audit in staged_audits(campaign)}
    for item in reversed(_issued(campaign)):
        if item.get("audit_id") not in staged and now - float(item.get("at", 0)) < ISSUE_TTL_SECONDS:
            return str(item.get("audit_id"))
    return None


def audit_due(campaign: Path) -> bool:
    campaign = Path(campaign)
    interval = every(campaign)
    revision = state_summary(campaign).get("revision") or 0
    if interval <= 0 or revision <= 0 or running(campaign):
        return False
    return revision - last_audit_revision(campaign) >= interval


def due_line(campaign: Path, revision: int) -> str:
    """How this edition asks for an audit that is due."""

    return edition.CONTINUITY_DUE.format(
        revision=revision, last=last_audit_revision(campaign), command=edition.helper_command("continuity")
    )


def build_packet(campaign: Path) -> dict[str, Any]:
    campaign = Path(campaign).resolve()
    summary = state_summary(campaign)
    revision = summary.get("revision") or 0
    audit_id = f"audit-r{revision}-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}"
    archives = sorted(str(path) for path in (campaign / "archive").glob("session_log_through_r*.md"))
    cards = sorted(
        str(path)
        for folder in ("characters", "places", "factions")
        for path in (campaign / folder).glob("*.md")
        if not path.name.startswith("_")
    )
    return {
        "audit_id": audit_id,
        "campaign": str(campaign),
        "staging_path": str(campaign / RUNTIME_DIR / AUDIT_DIR / f"{audit_id}.json"),
        "base_revision": revision,
        "since_revision": last_audit_revision(campaign),
        "records_language": records_language(campaign),
        "player_character": summary.get("player_name") or "",
        "cards": cards,
        "owners": [str(campaign / name) for name in (
            "current_state.yaml", "relationship_map.md", "active_cast.md", "knowledge_boundaries.md",
            "threads.md", "location_graph.md", "directives.md",
        ) if (campaign / name).is_file()],
        "session_logs": [*archives, str(campaign / "session_log.md")],
        "open_findings": [item["id"] for item in open_findings(campaign)],
        "precedence": PRECEDENCE,
        "max_findings": MAX_FINDINGS,
    }


def issue_packet(campaign: Path) -> dict[str, Any]:
    packet = build_packet(campaign)
    issued = _issued(Path(campaign))[-7:]
    issued.append({"audit_id": packet["audit_id"], "at": time.time(), "base_revision": packet["base_revision"]})
    (_runtime(Path(campaign)) / AUDIT_DIR).mkdir(parents=True, exist_ok=True)
    write_json_atomic(_runtime(Path(campaign)) / ISSUED_FILE, {"audits": issued})
    return packet


def _changed_since(root: Path | None, finding: dict[str, Any]) -> bool:
    """True when a commit after the audit already changed one of the finding's files."""

    if root is None:
        return False
    keys = _keys(finding["paths"])
    for folder in {(root / relative).parent for relative in finding["paths"]}:
        with contextlib.suppress(OSError):
            for path in folder.iterdir():
                if same_file_key(path.relative_to(root).as_posix()) in keys and path.stat().st_mtime > float(finding.get("staged_at", 0)):
                    return True
    return False


def _keys(paths: Iterable[str]) -> set[str]:
    return {same_file_key(path) for path in paths}  # a finding may spell a file otherwise than the disk does


def parse_resolutions(
    value: Any, open_ids: dict[str, dict[str, Any]], mutated: set[str], root: Path | None = None
) -> tuple[list[dict[str, str]], str]:
    """The distill's `continuity` entries, checked: (closures, problem or "")."""

    if value is None:
        return [], ""
    if not isinstance(value, list) or len(value) > 3 * MAX_FINDINGS:
        return [], "continuity must be an array of {id, resolution, reason}"
    closures: list[dict[str, str]] = []
    for index, item in enumerate(value):
        label = f"continuity[{index}]"
        if not isinstance(item, dict):
            return [], f"{label} must be an object"
        finding = open_ids.get(str(item.get("id", "")))
        if finding is None:
            return [], f"{label}.id '{item.get('id')}' is not an open finding"
        resolution = item.get("resolution")
        if resolution not in RESOLUTIONS:
            return [], f"{label}.resolution must be one of: {', '.join(RESOLUTIONS)}"
        reason = " ".join(str(item.get("reason", "")).split())
        if not reason or len(reason) > 400:
            return [], f"{label}.reason must be one line of at most 400 characters"
        if (
            resolution == "fixed"
            and finding["paths"]
            and not _keys(finding["paths"]) & _keys(mutated)
            and not _changed_since(root, finding)
        ):
            return [], (
                f"{label} says fixed but neither this distill nor any commit since the audit changed "
                f"{', '.join(finding['paths'])}; use ruled when the owner already holds the canon"
            )
        closures.append({"id": finding["id"], "resolution": resolution, "reason": reason})
    return closures, ""


def required_closures(open_count: int) -> int:
    return min(CLOSE_PER_DISTILL, open_count)


def record_closures(campaign: Path, closures: list[dict[str, str]], revision: int) -> None:
    if not closures:
        return
    closed = list(_closed(Path(campaign)).values())
    closed.extend({**item, "revision": revision} for item in closures)
    write_json_atomic(_runtime(Path(campaign)) / CLOSED_FILE, {"closed": closed[-500:]})


def rulings_block(closures: list[dict[str, str]], revision: int, findings: dict[str, dict[str, Any]]) -> str:
    lines = [f"### Continuity Rulings At Revision {revision}", ""]
    for item in closures:
        finding = findings.get(item["id"], {})
        canon = f" Canon: {finding['canonical']}" if finding.get("canonical") else ""
        lines.append(f"- {item['id']} ({item['resolution']}): {finding.get('issue', '')}{canon} — {item['reason']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("packet", "status"))
    parser.add_argument("campaign")
    args = parser.parse_args(argv)
    campaign = Path(args.campaign)
    if not (campaign / "current_state.yaml").is_file():
        print(json.dumps({"ok": False, "failure_category": "campaign_invalid", "failure_reason": "no current_state.yaml"}))
        return 2
    if args.command == "packet":
        print(json.dumps(issue_packet(campaign), ensure_ascii=False, indent=1))
        return 0
    print(json.dumps({"ok": True, "due": audit_due(campaign), "running": running(campaign),
                      "last_audit_revision": last_audit_revision(campaign), "open": open_findings(campaign)},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
