"""Living cards: replaced live values go to `## History`, refreshes are stamped, and a card that fell
behind the play is counted, shown in the capsule, and gated at the distill. Synthetic content only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import card_refresh
import check_runtime
import owner_ops
import rpg_state
import scene_capsule
from repog_runtime import runtime_settings


CARD = """# Ilse Varga

Tier: T2

First appeared: s001

Linked elements: Old Dock

## Core

- Status: alive
- Pronouns and address: she; 'Ilse'
- Kin: Tomas (brother, alive)
- Role: dock clerk at the old dock
- Home: the room above the net loft
- Speaks: plain, quick; calls Mira 'inspector'
- Aliases: the clerk

## Now

Counts crates at the old dock; owes the harbour master a favour.

## At-The-Table Agency Card

- Local role: dock clerk
- Current mundane task: counting the night's crates
- Routine and availability: at the dock from dusk to dawn
- Hard boundary: never lies about the ledger

## Default Posture

Wary of Mira; answers only what is asked.

## Depth

- Backstory: grew up on the river barges.
"""


def _read(campaign: Path, relative: str) -> str:
    return (campaign / relative).read_text(encoding="utf-8")


def _write(campaign: Path, relative: str, text: str) -> None:
    (campaign / relative).write_bytes(text.encode("utf-8"))


def _turn(operation_id: str = "t-1", expected: int = 0, *, ops: list[dict] | None = None, **extra) -> dict:
    payload = {
        "operation_id": operation_id,
        "expected_continuity_revision": expected,
        "boundary": "ordinary",
        "cause": "Ilse changed her life.",
        "changes": [
            {"id": "c", "kind": "npc_state", "established_delta": "Ilse moved.", "owners": ["characters/ilse.md"]}
        ],
        "mutations": [{"path": "characters/ilse.md", "ops": ops or [{"op": "append", "heading": "Now", "text": "- Day 2: left."}]}],
    }
    payload.update(extra)
    return payload


def _receipts(campaign: Path, revisions: range, text: str = "Ilse kept working.", path: str = "") -> None:
    blocks = []
    for revision in revisions:
        authorities = f"\n- Immediate authorities:\n  - c1 -> `{path}`" if path else ""
        blocks.append(f"### Durable Revision {revision}\n\n- Operation: op-{revision}\n- Cause: {text}{authorities}\n")
    _write(campaign, "session_log.md", "# Session Log\n\n" + "\n".join(blocks))


# ---------------------------------------------------------------------------
# update_fields and superseded values
# ---------------------------------------------------------------------------


def test_update_fields_sets_existing_lines_and_adds_missing_ones() -> None:
    text = owner_ops.apply_markdown_ops(
        CARD,
        [{"op": "update_fields", "heading": "Core", "values": {"Home": "a flat by the canal", "Faction": "none"}}],
        label="t",
    )
    core = text.split("## Core", 1)[1].split("## Now", 1)[0]
    assert "- Home: a flat by the canal\n" in core
    assert "- Faction: none\n" in core and core.index("Faction") > core.index("Aliases")
    assert text.count("- Home:") == 1


def test_update_fields_refuses_a_bad_shape() -> None:
    with pytest.raises(owner_ops.OwnerOpError):
        owner_ops.apply_markdown_ops(CARD, [{"op": "update_fields", "heading": "Core", "values": {}}], label="t")
    with pytest.raises(owner_ops.OwnerOpError):
        owner_ops.apply_markdown_ops(CARD, [{"op": "update_fields", "heading": "Core", "values": {"A: B": "x"}}], label="t")


def test_a_replaced_live_value_goes_to_history_with_its_revision(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    ops = [
        {"op": "update_fields", "heading": "Core", "values": {"Home": "a flat by the canal"}},
        {"op": "update_fields", "heading": "At-The-Table Agency Card", "values": {"Local role": "ferry ticket seller"}},
        {"op": "replace_section", "heading": "Default Posture", "text": "Trusts Mira since the fire."},
    ]
    result = rpg_state.commit_durable(campaign, _turn(ops=ops))

    note = _read(campaign, "characters/ilse.md")
    history = note.split("## History", 1)[1].split("## At-The-Table Agency Card", 1)[0]
    assert "- until r1 (evening): Home: the room above the net loft" in history
    assert "- until r1 (evening): At-The-Table Agency Card · Local role: dock clerk" in history
    assert "- until r1 (evening): Default Posture: Wary of Mira; answers only what is asked." in history
    assert card_refresh.HISTORY_NOTE in history
    assert "- Home: a flat by the canal" in note.split("## History", 1)[0]
    assert "card_history_kept" in [item["rule"] for item in result["warnings"]]


def test_an_extended_value_and_an_appended_now_line_are_not_superseded(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    ops = [
        {"op": "update_fields", "heading": "Core", "values": {"Kin": "Tomas (brother, alive); Ana (niece, alive)"}},
        {"op": "append", "heading": "Now", "text": "- Day 2: met the harbour master."},
    ]
    rpg_state.commit_durable(campaign, _turn(ops=ops))
    assert "## History" not in _read(campaign, "characters/ilse.md")


def test_a_clause_inserted_between_old_clauses_is_not_a_supersession() -> None:
    old = CARD
    new = CARD.replace(
        "- Routine and availability: at the dock from dusk to dawn",
        "- Routine and availability: at the dock from dusk to dawn; Sundays at the ferry",
    ).replace("- Kin: Tomas (brother, alive)", "- Kin: Ana (niece, alive); Tomas (brother, alive)")
    assert card_refresh.superseded(old, new, "characters") == []
    split = old.replace("- Hard boundary: never lies about the ledger", "- Hard boundary: a; b")
    widened = split.replace("- Hard boundary: a; b", "- Hard boundary: a; c; b")
    assert card_refresh.superseded(split, widened, "characters") == []
    narrowed = split.replace("- Hard boundary: a; b", "- Hard boundary: a")
    assert card_refresh.superseded(split, narrowed, "characters") == ["At-The-Table Agency Card · Hard boundary: a; b"]


def test_a_rewritten_now_keeps_the_lines_it_dropped(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    rpg_state.commit_durable(
        campaign, _turn(ops=[{"op": "replace_section", "heading": "Now", "text": "Sells ferry tickets now."}])
    )
    history = _read(campaign, "characters/ilse.md").split("## History", 1)[1]
    assert "Now: Counts crates at the old dock; owes the harbour master a favour." in history


def test_history_keeps_its_newest_entries() -> None:
    entries = "\n".join(f"- until r{number}: Home: house {number}" for number in range(1, 21))
    text, dropped = card_refresh.trim_history(f"# A\n\n## Now\n\nx\n\n## History\n\n{entries}\n\n## Depth\n\ny\n")
    assert dropped == 4
    assert "house 4\n" not in text and "house 5\n" in text and "house 20\n" in text
    assert text.endswith("## Depth\n\ny\n")


# ---------------------------------------------------------------------------
# Refresh stamps
# ---------------------------------------------------------------------------


def test_card_refresh_stamps_a_listed_card_even_without_a_change(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "characters/tomas.md", CARD.replace("Ilse Varga", "Tomas Varga"))
    rpg_state.commit_durable(campaign, _turn(card_refresh=["characters/ilse.md", "characters/tomas.md"]))
    for relative in ("characters/ilse.md", "characters/tomas.md"):
        note = _read(campaign, relative)
        assert card_refresh.refreshed_revision(note) == 1
        assert note.index("Linked elements:") < note.index("Card refreshed: 1") < note.index("## Core")
    rpg_state.commit_durable(campaign, _turn("t-2", 1, card_refresh=["characters/ilse.md"]))
    assert _read(campaign, "characters/ilse.md").count("Card refreshed:") == 1
    assert card_refresh.refreshed_revision(_read(campaign, "characters/ilse.md")) == 2


def test_a_created_card_is_stamped_at_creation(campaign: Path) -> None:
    payload = _turn()
    payload["mutations"] = [{"path": "characters/ilse.md", "create_text": CARD}]
    rpg_state.commit_durable(campaign, payload)
    assert card_refresh.refreshed_revision(_read(campaign, "characters/ilse.md")) == 1


@pytest.mark.parametrize("path", ["threads.md", "characters/_template.md", "characters/nobody.md"])
def test_card_refresh_takes_existing_cards_only(campaign: Path, path: str) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_durable(campaign, _turn(card_refresh=[path]))
    assert error.value.category == "input_invalid"


# ---------------------------------------------------------------------------
# Which cards fell behind
# ---------------------------------------------------------------------------


def test_activity_counts_receipts_that_write_or_name_the_card(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _receipts(campaign, range(1, 5), "Ilse counted crates.")
    _write(
        campaign,
        "session_log.md",
        _read(campaign, "session_log.md")
        + "\n### Durable Revision 5\n\n- Cause: someone else.\n- Immediate authorities:\n  - c1 -> `characters/ilse.md`\n"
        + "\n### Durable Revision 6\n\n- Cause: the clerk left early.\n"
        + "\n### Durable Revision 7\n\n- Cause: Mira slept.\n",
    )
    info = card_refresh.activity(campaign)["characters/ilse.md"]
    assert info["count"] == 6  # four by name, one written, one by alias; Mira's sleep is not hers
    assert info["refreshed"] is None


def test_a_card_is_due_at_the_threshold_and_a_refresh_resets_it(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _receipts(campaign, range(1, 8))
    assert card_refresh.due_cards(campaign) == []
    _receipts(campaign, range(1, 9))
    due = card_refresh.due_cards(campaign)
    assert [item["path"] for item in due] == ["characters/ilse.md"] and due[0]["count"] == 8
    _write(campaign, "characters/ilse.md", card_refresh.stamp_refresh(CARD, 6))
    assert card_refresh.activity(campaign)["characters/ilse.md"]["count"] == 2
    assert card_refresh.due_cards(campaign) == []


def test_the_threshold_comes_from_the_play_profile(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _receipts(campaign, range(1, 4))
    profile = _read(campaign, "play_profile.yaml")
    _write(campaign, "play_profile.yaml", profile + "runtime:\n  card_refresh_after: 3\n")
    assert [item["path"] for item in card_refresh.due_cards(campaign)] == ["characters/ilse.md"]
    _write(campaign, "play_profile.yaml", profile + "runtime:\n  card_refresh_after: 0\n")
    assert card_refresh.due_cards(campaign) == []


def test_the_profile_check_knows_card_refresh_after() -> None:
    found: list[str] = []

    def add(severity: str, rule: str, message: str, path: Path, **extra: object) -> None:
        found.append(rule)

    check_runtime.check_profile("runtime:\n  card_refresh_after: 6\n", Path("play_profile.yaml"), add)
    assert [rule for rule in found if rule.startswith("runtime_")] == []
    check_runtime.check_profile("runtime:\n  card_refresh_after: soon\n", Path("play_profile.yaml"), add)
    assert [rule for rule in found if rule.startswith("runtime_")] == ["runtime_setting_invalid"]


def test_the_full_check_reports_a_card_behind_the_play(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _receipts(campaign, range(1, 9))
    found: list[tuple[str, str, str]] = []
    check_runtime.check_cards(campaign, lambda severity, rule, message, path, **extra: found.append((severity, rule, message)))
    assert [(severity, rule) for severity, rule, _ in found] == [("warning", "card_refresh_due")]
    assert "Ilse Varga" in found[0][2] and "has never been refreshed" in found[0][2] and "card_refresh" in found[0][2]


# ---------------------------------------------------------------------------
# The distill gate
# ---------------------------------------------------------------------------


def test_the_gate_scope_finds_what_the_full_check_finds_for_every_gated_rule(campaign: Path) -> None:
    """A gated rule that the short scope does not reach would let a distill pass unseen."""

    long_now = "## Now\n\n" + "x" * 801 + "\n\n"
    stacked = "".join(f"## Current State (day {day})\n\nTired.\n\n" for day in range(1, 4))
    history = "## History\n\nAt fifteen he had a lover in the guard.\n"
    _write(campaign, "characters/davin.md", f"# Davin\n\nTier: T2\n\n{long_now}{stacked}{history}")
    _write(campaign, "characters/edda.md", f"# Edda Vale\n\nTier: T2\n\n{long_now}")
    _write(campaign, "characters/witness.md", "# Witness\n\nTier: T2\n\n## Core\n\n- Status: dead\n")
    state = _read(campaign, "current_state.yaml")
    _write(campaign, "current_state.yaml", state.replace("  present_npcs: []", "  present_npcs: [Davin]", 1))
    _write(
        campaign,
        "active_cast.md",
        "# Active Cast\n\n| NPC | Availability | Revision |\n| --- | --- | ---: |\n| Witness | mornings | 3 |\n",
    )
    _write(
        campaign,
        "relationship_map.md",
        "# Relationship Map\n\n| From | Direction | To | Relation | Status | Revision |\n"
        "| --- | --- | --- | --- | --- | ---: |\n| Mira | -> | Witness | informant | active | 3 |\n",
    )
    _write(
        campaign,
        "location_graph.md",
        "# Location Graph\n\n| From | Direction | To | Travel |\n| --- | --- | --- | --- |\n"
        "| Lighthouse | <-> | Fish Market | short walk |\n",
    )
    _write(
        campaign,
        "directives.md",
        "# Directives\n\n| Id | Scope | Directive | Source | Status |\n| --- | --- | --- | --- | --- |\n"
        "| D-001 | check | acknowledge now_overflow for Edda Vale | OOC, revision 2 | active |\n",
    )
    _receipts(campaign, range(1, 10), "Davin kept watch.")

    def gated(scope: str) -> list[dict]:
        found = rpg_state._candidate_checker().check_campaign(campaign, scope=scope)["findings"]
        return [finding for finding in found if finding["rule"] in rpg_state.DISTILL_GATE_RULES]

    assert {finding["rule"] for finding in gated("gate")} == rpg_state.DISTILL_GATE_RULES
    assert gated("gate") == gated("full")
    assert {item["severity"] for item in gated("gate") if item["rule"] == "now_overflow"} == {"warning", "info"}


def _due_finding(monkeypatch: pytest.MonkeyPatch, campaign: Path) -> None:
    finding = {
        "severity": "warning",
        "rule": "card_refresh_due",
        "message": "Ilse Varga has never been refreshed.",
        "path": str(campaign / "characters/ilse.md"),
    }
    fake = {"ok": True, "error_count": 0, "warning_count": 1, "findings": [finding]}
    monkeypatch.setattr(rpg_state._candidate_checker(), "check_campaign", lambda root, scope="full": fake)


def _distill(**extra) -> dict:
    return {"operation_id": "d-1", "expected_continuity_revision": 0, "trigger": "manual", **extra}


def _present(campaign: Path) -> None:
    state = _read(campaign, "current_state.yaml").replace("  present_npcs: []", "  present_npcs:\n    - Ilse Varga")
    _write(campaign, "current_state.yaml", state)


def test_an_edit_alone_does_not_reconcile_a_card_behind_the_play(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _due_finding(monkeypatch, campaign)
    payload = _distill(mutations=[{"path": "characters/ilse.md", "ops": [{"op": "append", "heading": "Now", "text": "- x"}]}])
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, payload)
    assert error.value.category == "distill_unreconciled"
    assert "card_refresh" in str(error.value)


def test_a_listed_refresh_passes_the_gate_and_stamps_the_card(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _due_finding(monkeypatch, campaign)
    payload = _distill(
        mutations=[{"path": "characters/ilse.md", "ops": [{"op": "update_fields", "heading": "Core", "values": {"Role": "ferry clerk"}}]}],
        card_refresh=["characters/ilse.md"],
    )
    result = rpg_state.commit_distill(campaign, payload)
    note = _read(campaign, "characters/ilse.md")
    assert result["ok"] and card_refresh.refreshed_revision(note) == 0
    assert "Role: dock clerk at the old dock" in note.split("## History", 1)[1]
    assert "characters/ilse.md" in _read(campaign, "session_log.md").split("Distilled Through Revision", 1)[1]


def test_a_card_away_from_the_scene_may_go_to_the_curator(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _due_finding(monkeypatch, campaign)
    payload = _distill(deferred_reconcile=[{"path": "characters/ilse.md", "reason": "refresh the live sections"}])
    assert rpg_state.commit_distill(campaign, payload)["ok"]


def test_a_card_in_the_scene_cannot_be_deferred(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _present(campaign)
    _due_finding(monkeypatch, campaign)
    payload = _distill(deferred_reconcile=[{"path": "characters/ilse.md", "reason": "refresh the live sections"}])
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, payload)
    assert "in the scene now" in str(error.value.extra)


def test_hot_paths_are_the_present_people_and_the_scene_place(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _write(campaign, "places/old_dock.md", "# Old Dock\n\nTier: T2\n\n## Core\n\n- Status: intact\n")
    assert card_refresh.hot_paths(campaign) == {"places/old_dock.md"}
    _present(campaign)
    assert card_refresh.hot_paths(campaign) == {"places/old_dock.md", "characters/ilse.md"}


# ---------------------------------------------------------------------------
# The capsule
# ---------------------------------------------------------------------------


def _capsule(campaign: Path, prompt: str = "I ask Ilse about the crates.") -> str:
    text, _ = scene_capsule.compose(campaign, prompt, session_id="s", settings=runtime_settings(campaign), full=True)
    return text


def test_the_capsule_marks_a_card_behind_the_play(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    _present(campaign)
    assert "Card: behind the play" not in _capsule(campaign)
    _receipts(campaign, range(1, 9))
    assert "  Card: behind the play since it was made" in _capsule(campaign)


def test_the_capsule_shows_the_scene_place_or_says_it_has_no_note(campaign: Path) -> None:
    capsule = _capsule(campaign)
    assert "[place] old_dock: no place note" in capsule and "never borrow another place's card" in capsule
    _write(
        campaign,
        "places/old_dock.md",
        "# Old Dock\n\nTier: T2\n\n## Core\n\n- Status: intact\n- Held or run by: the harbour master\n"
        "- Access: open by day\n- Aliases: old_dock\n\n## Now\n\nQuiet since the fire.\n\n"
        "## Presence Logic\n\n- Ilse at night; porters at dawn.\n",
    )
    capsule = _capsule(campaign)
    assert "[place] Old Dock (places/old_dock.md)" in capsule
    assert "  Held or run by: the harbour master" in capsule
    assert "  Now: Quiet since the fire." in capsule and "  Presence Logic: Ilse at night; porters at dawn." in capsule


def test_a_rule_that_cannot_run_is_reported_not_passed(campaign: Path, monkeypatch) -> None:
    import card_refresh
    import check_state
    import hook_failures

    def broken(*args, **kwargs):
        raise KeyError("a line of the campaign")

    for name in ("due_cards", "due_rows", "place_conflicts", "frame_stale", "promotions"):
        monkeypatch.setattr(card_refresh, name, broken)
    findings = check_state.check_campaign(campaign, scope="full")["findings"]
    missed = [item["message"] for item in findings if item["rule"] == "check_incomplete"]
    assert sorted(message.split()[0] for message in missed) == [
        "card_refresh_due", "place_conflict", "row_refresh_due", "scene_frame_stale", "tier_promotion_pending",
    ]
    assert all("KeyError" in message and "a line of the campaign" not in message for message in missed)
    # A background step that failed once may have met a file held for a moment; twice is worth a line.
    assert not [item for item in findings if item["rule"] == "hook_step_failing"]
    for _ in range(2):
        hook_failures.note(campaign, "scene capsule", KeyError("a line of the campaign"))
    (failing,) = [
        item for item in check_state.check_campaign(campaign, scope="full")["findings"] if item["rule"] == "hook_step_failing"
    ]
    assert failing["severity"] == "info" and "scene capsule: KeyError (2 times" in failing["message"]


# ---------------------------------------------------------------------------
# What a commit says about the distill it asks for
# ---------------------------------------------------------------------------


def _behind_the_play(campaign: Path) -> None:
    """Forty-four revisions with a card, a row, a home, and an audit finding that nobody has brought up to date."""

    for name, region in (("Harbour Row", "Lower Town"), ("Hill Street", "Upper Town")):
        text = f"# {name}\n\nTier: T2\n\n## Core\n\n- Region or parent place: {region}\n"
        (campaign / "places").mkdir(exist_ok=True)
        _write(campaign, f"places/{name.lower().replace(' ', '_')}.md", text)
    _write(campaign, "characters/ilse.md", CARD.replace("the room above the net loft", "Hill Street, Harbour Row"))
    _write(
        campaign,
        "relationship_map.md",
        "# Relationship Map\n\n| From | Direction | To | Relation | Status | Revision |\n"
        "| --- | --- | --- | --- | --- | ---: |\n| Mira | <-> | Ilse Varga | wary | active | 2 |\n",
    )
    finding = {
        "id": "C1",
        "paths": ["characters/ilse.md"],
        "issue": "Her barge is named two ways.",
        "canonical": "The barge is the Heron.",
        "fix": "Write the Heron in her Depth.",
    }
    audits = campaign / ".repog-runtime" / "continuity"
    audits.mkdir(parents=True)
    audit = {"audit_id": "audit-r3-1", "base_revision": 3, "findings": [finding]}
    (audits / "audit-r3-1.json").write_text(json.dumps(audit), encoding="utf-8")
    _receipts(campaign, range(1, 45))
    log = _read(campaign, "session_log.md")
    marker = "### Distilled Through Revision 40\n\n- Trigger: test setup\n\n### Durable Revision 41\n"
    _write(campaign, "session_log.md", log.replace("### Durable Revision 41\n", marker))
    state = _read(campaign, "current_state.yaml")
    for key, value in (("continuity_revision", 44), ("last_distilled_revision", 40), ("durable_turns_since_distill", 4)):
        state = state.replace(f"{key}: 0", f"{key}: {value}")
    _write(campaign, "current_state.yaml", state)


def test_a_commit_that_asks_for_a_distill_names_all_the_gate_will_refuse(campaign: Path) -> None:
    _behind_the_play(campaign)
    result = rpg_state.commit_durable(campaign, _turn("t-45", 44))
    assert result["full_distill_required"] is True and result["continuity_revision"] == 45
    first, *ahead = result["distill_ahead"]
    assert first["rule"] == "continuity_audit_due" and "audit due (r45, last audit r3)" in first["message"]
    assert [(item["path"], item["rule"]) for item in ahead] == [
        ("characters/ilse.md", "card_refresh_due"),
        ("relationship_map.md", "row_refresh_due"),
        ("characters/ilse.md", "place_conflict"),
        ("characters/ilse.md", "continuity_open"),
    ]
    # The same list, word for word where it matters, is what a distill that answers none of it is refused with.
    with pytest.raises(rpg_state.RPGStateError) as error:
        rpg_state.commit_distill(campaign, _distill(expected_continuity_revision=45))
    refused = {(item["path"], item["rule"]) for item in error.value.extra["unreconciled"]}
    assert refused == {(item["path"], item["rule"]) for item in ahead}
    # So the first distill call can answer all of it.
    answer = _distill(
        expected_continuity_revision=45,
        mutations=[
            {
                "path": "characters/ilse.md",
                "ops": [
                    {"op": "update_fields", "heading": "Core", "values": {"Home": "Harbour Row"}},
                    {"op": "update_fields", "heading": "Depth", "values": {"Backstory": "grew up on the barge Heron."}},
                ],
            },
            {
                "path": "relationship_map.md",
                "ops": [{"op": "set_cells", "key": ["Mira", "<->", "Ilse Varga"], "cells": {"Relation": "trusting"}}],
            },
        ],
        card_refresh=["characters/ilse.md"],
        continuity=[{"id": "audit-r3-1:C1", "resolution": "fixed", "reason": "Depth names the Heron."}],
    )
    assert rpg_state.commit_distill(campaign, answer)["ok"]


def test_a_commit_with_nothing_waiting_says_nothing_more(campaign: Path) -> None:
    _write(campaign, "characters/ilse.md", CARD)
    result = rpg_state.commit_durable(campaign, _turn())
    assert not result["full_distill_required"] and "distill_ahead" not in result
    result = rpg_state.commit_durable(campaign, _turn("t-2", 1, boundary="full_distill"))
    assert result["full_distill_required"] and "distill_ahead" not in result


def test_a_retry_repeats_what_the_distill_needs(campaign: Path) -> None:
    _behind_the_play(campaign)
    sent = _turn("t-45", 44)
    first = rpg_state.commit_durable(campaign, sent)
    again = rpg_state.commit_durable(campaign, sent)
    assert again["idempotent"] and again["distill_ahead"] == first["distill_ahead"]


def test_a_preview_that_fails_leaves_the_commit_standing(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import continuity
    import hook_failures

    def broken(*args, **kwargs):
        raise KeyError("a line of the campaign")

    _behind_the_play(campaign)
    monkeypatch.setattr(continuity, "open_findings", broken)
    result = rpg_state.commit_durable(campaign, _turn("t-45", 44))
    assert result["ok"] and result["continuity_revision"] == 45
    assert "continuity_open" not in [item["rule"] for item in result["distill_ahead"]]
    record = (campaign / hook_failures.FILE).read_text(encoding="utf-8")
    assert "distill preview" in record and "a line of the campaign" not in record
