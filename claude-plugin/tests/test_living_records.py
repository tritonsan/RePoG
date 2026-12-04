"""Rows that fell behind, tiers that follow the play, places the cards keep apart, and the continuity
audit. Synthetic content only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import card_refresh
import continuity
import hook_entry
import rpg_state
import scene_capsule
from repog_runtime import runtime_settings


CARD = """# Ilse Varga

Tier: T1

First appeared: s001

Linked elements: Old Dock

Power Band: plain

## Core

- Status: alive
- Role: dock clerk
- Home: Harbour Row

## Now

Counts crates at the old dock.
"""

ROWS = """# Relationship Map

| From | Direction | To | Relation | Status | Revision |
| --- | --- | --- | --- | --- | ---: |
| Mira | <-> | Ilse Varga | wary | active | 2 |
| Ilse Varga | <-> | Tomas Varga | siblings | active | 2 |
"""

CAST = """# Active Cast

| NPC | Tier | Current location | Revision |
| --- | --- | --- | ---: |
| Ilse Varga | T1 | old_dock | 2 |
"""


def _write(campaign: Path, relative: str, text: str) -> None:
    (campaign / relative).parent.mkdir(parents=True, exist_ok=True)
    (campaign / relative).write_bytes(text.encode("utf-8"))


def _read(campaign: Path, relative: str) -> str:
    return (campaign / relative).read_text(encoding="utf-8")


def _log(campaign: Path, revisions: range, text: str) -> None:
    """Receipts for these revisions, with the state's revision moved to the last one."""

    blocks = [f"### Durable Revision {revision}\n\n- Cause: {text}\n" for revision in revisions]
    _write(campaign, "session_log.md", "# Session Log\n\n" + "\n".join(blocks))
    state = _read(campaign, "current_state.yaml")
    state = state.replace("continuity_revision: 0", f"continuity_revision: {revisions[-1]}")
    state = state.replace("durable_turns_since_distill: 0", f"durable_turns_since_distill: {len(revisions)}")
    _write(campaign, "current_state.yaml", state)


def _quiet_check(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = {"ok": True, "error_count": 0, "warning_count": 0, "findings": []}
    monkeypatch.setattr(rpg_state._candidate_checker(), "check_campaign", lambda root, scope="full": fake)


def _distill(**extra) -> dict:
    return {"operation_id": "d-1", "expected_continuity_revision": "current", "trigger": "manual", **extra}


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


def test_rows_fall_behind_when_later_receipts_name_them(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "relationship_map.md", ROWS)
    _write(campaign, "active_cast.md", CAST)
    _log(campaign, range(1, 11), "Ilse counted crates.")
    labels = {row["label"]: row["count"] for row in card_refresh.due_rows(campaign)}
    # Receipts 3-10 name Ilse: the player character's row and her cast row; the sibling row needs Tomas too.
    assert labels == {"Mira <-> Ilse Varga": 8, "Ilse Varga": 8}


def test_a_distill_refuses_a_row_behind_until_set_cells_stamps_it(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_check(monkeypatch)
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "relationship_map.md", ROWS)
    _write(campaign, "active_cast.md", CAST.replace("| 2 |", "| 20 |"))
    _log(campaign, range(1, 11), "Ilse counted crates.")
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill())
    assert error.value.category == "distill_unreconciled" and "row_refresh_due" in str(error.value)
    ops = [{"op": "set_cells", "key": ["Mira", "<->", "Ilse Varga"], "cells": {"Relation": "trusting"}}]
    result = rpg_state.commit_distill(campaign, _distill(mutations=[{"path": "relationship_map.md", "ops": ops}]))
    assert result["ok"]
    assert "| Mira | <-> | Ilse Varga | trusting | active | 10 |" in _read(campaign, "relationship_map.md")


def test_the_capsule_lists_a_present_persons_rows_behind(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "relationship_map.md", ROWS)
    _write(campaign, "active_cast.md", CAST)
    _log(campaign, range(1, 11), "Ilse counted crates.")
    state = _read(campaign, "current_state.yaml").replace("  present_npcs: []", "  present_npcs:\n    - Ilse Varga")
    _write(campaign, "current_state.yaml", state)
    text, _ = scene_capsule.compose(campaign, "I wave.", session_id="s", settings=runtime_settings(campaign), full=True)
    assert "  Rows behind the play: Mira <-> Ilse Varga (relationship_map, r2); Ilse Varga (active_cast, r2)" in text


# ---------------------------------------------------------------------------
# Tiers
# ---------------------------------------------------------------------------


def test_a_card_the_play_keeps_naming_is_raised_at_the_distill(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_check(monkeypatch)
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "creation_ledger.md", "# Ledger\n\n## Active Creations\n\n- `Ilse Varga | character | T1 | s001 | characters/ilse.md | active`\n")
    _log(campaign, range(1, 16), "Ilse kept the ledger.")
    _write(campaign, "relationship_map.md", "# Relationship Map\n")
    _write(campaign, "active_cast.md", "# Active Cast\n")
    assert [item["to"] for item in card_refresh.promotions(campaign)] == [2]

    result = rpg_state.commit_distill(campaign, _distill())

    assert result["promoted"] == [{"path": "characters/ilse.md", "from": "T1", "to": "T2", "count": 15}]
    card = _read(campaign, "characters/ilse.md")
    assert "Tier: T2\n" in card and "Tier raised: T1 → T2 at r15" in card
    assert "Tier: T1" in card.split("## History", 1)[1]
    assert "| T2 |" in _read(campaign, "creation_ledger.md")
    assert [item["path"] for item in card_refresh.due_cards(campaign)] == ["characters/ilse.md"]

    rpg_state.commit_distill(campaign, _distill(operation_id="d-2", card_refresh=["characters/ilse.md"]))
    assert "Tier raised" not in _read(campaign, "characters/ilse.md")
    assert card_refresh.due_cards(campaign) == []


def test_fifty_revisions_raise_a_t1_card_straight_to_t3(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _log(campaign, range(1, 51), "Ilse again.")
    assert card_refresh.promotions(campaign)[0]["to"] == 3


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------


def _places(campaign: Path) -> None:
    _write(campaign, "places/harbour_row.md", "# Harbour Row\n\nTier: T2\n\n## Core\n\n- Region or parent place: Lower Town\n")
    _write(campaign, "places/hill_street.md", "# Hill Street\n\nTier: T2\n\n## Core\n\n- Region or parent place: Upper Town\n")
    _write(campaign, "places/net_loft.md", "# Net Loft\n\nTier: T2\n\n## Core\n\n- Region or parent place: Harbour Row\n")


def test_a_home_naming_two_separate_places_is_a_conflict(campaign: Path) -> None:
    _places(campaign)
    _write(campaign, "characters/ilse.md", CARD.replace("- Home: Harbour Row", "- Home: Hill Street, Harbour Row"))
    conflicts = card_refresh.place_conflicts(campaign)
    assert [(item["path"], [place[0] for place in item["places"]]) for item in conflicts] == [
        ("characters/ilse.md", ["Harbour Row", "Hill Street"])
    ]
    _write(campaign, "characters/ilse.md", CARD.replace("- Home: Harbour Row", "- Home: Net Loft, Harbour Row"))
    assert card_refresh.place_conflicts(campaign) == []  # the loft is on Harbour Row


def test_a_distill_refuses_a_place_conflict_until_the_card_agrees(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_check(monkeypatch)
    _places(campaign)
    _write(campaign, "characters/ilse.md", CARD.replace("- Home: Harbour Row", "- Home: Hill Street, Harbour Row"))
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill())
    assert "place_conflict" in str(error.value)
    fix = [{"op": "update_fields", "heading": "Core", "values": {"Home": "Harbour Row"}}]
    assert rpg_state.commit_distill(campaign, _distill(mutations=[{"path": "characters/ilse.md", "ops": fix}]))["ok"]


# ---------------------------------------------------------------------------
# Continuity audit
# ---------------------------------------------------------------------------


def _findings(campaign: Path, *findings: dict) -> None:
    payload = {"audit_id": "audit-r40-1", "base_revision": 40, "findings": list(findings)}
    _write(campaign, ".repog-runtime/continuity/audit-r40-1.json", json.dumps(payload))


FATHER = {
    "id": "C1",
    "paths": ["characters/ilse.md"],
    "issue": "Her father's death is told two ways.",
    "statements": [{"text": "a heart attack in the bakery", "source": "r12"}, {"text": "a shipyard fall", "source": "r38"}],
    "canonical": "He died of a heart attack in the bakery.",
    "rule": "earlier",
    "fix": "Write the bakery death in characters/ilse.md Depth.",
}


def test_an_audit_is_due_every_so_many_revisions(campaign: Path) -> None:
    state = _read(campaign, "current_state.yaml")
    _write(campaign, "current_state.yaml", state.replace("continuity_revision: 0", "continuity_revision: 39"))
    assert not continuity.audit_due(campaign)
    _write(campaign, "current_state.yaml", state.replace("continuity_revision: 0", "continuity_revision: 40"))
    assert continuity.audit_due(campaign)
    packet = continuity.issue_packet(campaign)
    assert packet["base_revision"] == 40 and packet["staging_path"].endswith(f"{packet['audit_id']}.json")
    assert continuity.running(campaign) == packet["audit_id"] and not continuity.audit_due(campaign)
    profile = _read(campaign, "play_profile.yaml")
    _write(campaign, "play_profile.yaml", profile + "runtime:\n  continuity_audit_every: 0\n")
    assert continuity.every(campaign) == 0


def test_a_distill_closes_open_findings_and_records_the_ruling(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_check(monkeypatch)
    _write(campaign, "characters/ilse.md", CARD)
    _findings(campaign, FATHER)
    assert [item["id"] for item in continuity.open_findings(campaign)] == ["audit-r40-1:C1"]
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill())
    assert "continuity_open" in str(error.value) and "audit-r40-1:C1" in str(error.value)
    assert "Canon: He died of a heart attack in the bakery." in json.dumps(error.value.extra)
    closure = [{"id": "audit-r40-1:C1", "resolution": "fixed", "reason": "Depth now holds the bakery death."}]
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill(continuity=closure))
    assert "neither this distill nor any commit since the audit changed characters/ilse.md" in str(error.value)
    fix = [{"op": "append", "heading": "Now", "text": "- Her father died of a heart attack in the bakery."}]
    result = rpg_state.commit_distill(
        campaign, _distill(mutations=[{"path": "characters/ilse.md", "ops": fix}], continuity=closure)
    )
    assert result["ok"] and continuity.open_findings(campaign) == []
    log = _read(campaign, "session_log.md")
    assert "### Continuity Rulings At Revision 0" in log  # the fixture state is at revision 0
    assert "audit-r40-1:C1 (fixed): Her father's death is told two ways. Canon: He died of a heart attack" in log


def test_not_a_conflict_needs_only_a_reason(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _quiet_check(monkeypatch)
    _findings(campaign, FATHER)
    closure = [{"id": "audit-r40-1:C1", "resolution": "not_a_conflict", "reason": "Two different men."}]
    assert rpg_state.commit_distill(campaign, _distill(continuity=closure))["ok"]
    assert continuity.open_findings(campaign) == []


def test_the_capsule_shows_open_findings_with_their_canon(campaign: Path) -> None:
    _findings(campaign, FATHER)
    text, _ = scene_capsule.compose(campaign, "I look around.", session_id="s", settings=runtime_settings(campaign), full=True)
    assert "[continuity] 1 open; the next full distill closes at least 1" in text
    assert "- audit-r40-1:C1 (characters/ilse.md): Her father's death is told two ways. Canon: He died" in text


def test_the_auditor_may_write_only_its_findings_file(campaign: Path, capsys: pytest.CaptureFixture[str]) -> None:
    allowed = campaign / ".repog-runtime" / "continuity" / "audit-r40-1.json"
    for path, denied in ((allowed, False), (campaign / "characters" / "ilse.md", True)):
        hook_entry.pretool({
            "agent_type": "repog:repog-continuity-auditor",
            "tool_name": "Write",
            "cwd": str(campaign.parent),
            "tool_input": {"file_path": str(path)},
        })
        output = capsys.readouterr().out
        assert ('"deny"' in output) is denied, path


def test_a_finding_fixed_by_an_earlier_commit_or_ruled_closes(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import time

    _quiet_check(monkeypatch)
    frame = {**FATHER, "id": "C2", "paths": ["current_state.yaml"], "issue": "The scene summary is old."}
    _findings(campaign, FATHER, frame)
    fixed = [{"id": "audit-r40-1:C2", "resolution": "fixed", "reason": "A checkpoint set the frame."}]
    ruled = [{"id": "audit-r40-1:C1", "resolution": "ruled", "reason": "The card already holds the canon."}]
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill(continuity=fixed + ruled))
    assert "use ruled when the owner already holds the canon" in str(error.value)
    later = time.time() + 5
    os.utime(campaign / "current_state.yaml", (later, later))  # a checkpoint wrote it after the audit
    assert rpg_state.commit_distill(campaign, _distill(continuity=fixed + ruled))["ok"]
    log = _read(campaign, "session_log.md")
    assert "audit-r40-1:C1 (ruled)" in log and "audit-r40-1:C2 (fixed)" in log


def test_a_scene_frame_left_behind_is_reported_until_a_commit_sets_it(campaign: Path) -> None:
    state = _read(campaign, "current_state.yaml")
    _write(campaign, "current_state.yaml", state.replace("continuity_revision: 0", "continuity_revision: 30"))
    assert card_refresh.frame_stale(campaign) == {"since": None, "behind": 30}
    text, _ = scene_capsule.compose(campaign, "I look around.", session_id="s", settings=runtime_settings(campaign), full=True)
    assert "[state] scene frame behind the play (last set long ago)" in text
    moved = _read(campaign, "current_state.yaml").replace(
        "summary: The interview is unresolved.", "summary: The witness named the courier."
    )
    rpg_state._stamp_frame(campaign, _read(campaign, "current_state.yaml"), {"current_state.yaml": moved.encode("utf-8")}, 30)
    assert card_refresh.frame_revision(campaign) == 30 and card_refresh.frame_stale(campaign) is None
    anchor_only = _read(campaign, "current_state.yaml").replace(
        "resume_anchor: The witness waits for the next question.", "resume_anchor: The witness is gone."
    )
    rpg_state._stamp_frame(campaign, _read(campaign, "current_state.yaml"), {"current_state.yaml": anchor_only.encode("utf-8")}, 31)
    assert card_refresh.frame_revision(campaign) == 30  # the anchor alone is not the frame
