"""Two spellings of one file are one file, whatever the file system folds."""

from __future__ import annotations

from pathlib import Path

import pytest

import rpg_state


def _distill(campaign: Path, *mutations: dict) -> dict:
    return rpg_state.commit_distill(
        campaign,
        {
            "operation_id": "d-1",
            "expected_continuity_revision": 0,
            "trigger": "manual",
            "mutations": list(mutations),
        },
    )


def _append(path: str, heading: str, text: str) -> dict:
    return {"path": path, "ops": [{"op": "append", "heading": heading, "text": text}]}


@pytest.mark.parametrize("path", ["session_log.md", "Session_Log.md", "SESSION_LOG.MD"])
def test_a_distill_cannot_edit_the_log_in_any_spelling(campaign: Path, path: str) -> None:
    before = (campaign / "session_log.md").read_bytes()
    with pytest.raises(rpg_state.RPGStateError) as refused:
        _distill(campaign, _append(path, "Entries", "- A forged line."))
    assert refused.value.category == "path_forbidden" and "session_log.md" in str(refused.value)
    assert (campaign / "session_log.md").read_bytes() == before


def test_two_edits_of_one_file_in_two_spellings_both_land(campaign: Path) -> None:
    (campaign / "player_ties.md").write_text("# Player Ties\n\n## Ties\n\n- Courier: owed a favour.\n", encoding="utf-8")
    result = _distill(
        campaign,
        _append("player_ties.md", "Ties", "- Witness: wary."),
        _append("Player_Ties.md", "Ties", "- Clerk: friendly."),
    )
    text = (campaign / "player_ties.md").read_text(encoding="utf-8")
    assert "Witness: wary." in text and "Clerk: friendly." in text
    assert [name for name in result["changed_files"] if "ties" in name.lower()] == ["player_ties.md"]


def _durable(campaign: Path, **extra) -> dict:
    return rpg_state.commit_durable(
        campaign,
        {
            "operation_id": "t-1",
            "expected_continuity_revision": 0,
            "boundary": "ordinary",
            "cause": "The Witness talked.",
            "resume_impact": "Keep the talk.",
            **extra,
        },
    )


def test_a_durable_change_names_its_owner_in_either_spelling(campaign: Path) -> None:
    change = {"id": "c", "kind": "character_state", "established_delta": "The Witness talked.", "owners": ["characters/Witness.md"]}
    edit = {"path": "characters/witness.md", "ops": [{"op": "replace_section", "heading": "Current State", "text": "Calm."}]}
    result = _durable(campaign, changes=[change], mutations=[edit])
    assert "characters/witness.md" in result["changed_files"]
    assert "Calm." in (campaign / "characters" / "witness.md").read_text(encoding="utf-8")
    assert "characters/Witness.md" not in (campaign / "session_log.md").read_text(encoding="utf-8")


def _edit_state(path: str) -> dict:
    return {"path": path, "ops": [{"op": "replace_section", "heading": "Current State", "text": "Calm."}]}


def _change(*owners: str) -> dict:
    return {"id": "c", "kind": "npc_state", "established_delta": "Calm now.", "owners": list(owners)}


def test_whether_a_name_that_only_folds_to_another_is_that_note_is_up_to_the_disk(campaign: Path) -> None:
    """`str.casefold` takes `weiss` for `weiß`. Windows and Linux do not; a disk that folds as far, as macOS may, does."""

    note = "# Weiß\n\n## Current State\n\nNervous.\n"
    folder = campaign / "characters"
    (folder / "weiß.md").write_text(note, encoding="utf-8")
    save = {"changes": [_change("characters/weiss.md")], "mutations": [_edit_state("characters/weiss.md")]}
    if (folder / "weiss.md").exists():
        assert "characters/weiß.md" in _durable(campaign, **save)["changed_files"]
        assert "Calm." in (folder / "weiß.md").read_text(encoding="utf-8")
        return
    with pytest.raises(rpg_state.RPGStateError) as refused:
        _durable(campaign, **save)
    assert "weiss.md" in str(refused.value)
    assert (folder / "weiß.md").read_text(encoding="utf-8") == note


def test_one_save_may_change_a_note_and_begin_one_that_only_folds_to_it(campaign: Path) -> None:
    folder = campaign / "characters"
    (folder / "weiß.md").write_text("# Weiß\n\n## Current State\n\nNervous.\n", encoding="utf-8")
    if (folder / "weiss.md").exists():
        pytest.skip("this file system takes the two names for one")
    note = "# Weiss\n\n## Agency Card\n\n- Tier: T1\n- Role: ferryman\n"
    _durable(
        campaign,
        changes=[_change("characters/weiss.md", "characters/weiß.md")],
        mutations=[{"path": "characters/weiss.md", "create_text": note}, _edit_state("characters/weiß.md")],
    )
    assert "Calm." in (folder / "weiß.md").read_text(encoding="utf-8")
    assert "ferryman" in (folder / "weiss.md").read_text(encoding="utf-8")


def test_the_nearest_of_two_spellings_is_not_guessed(campaign: Path) -> None:
    """Where `Orla.md` and `orla.md` are two notes, `ORLA.md` is neither, and one save may change both."""

    folder = campaign / "characters"
    for name in ("Orla.md", "orla.md"):
        (folder / name).write_text(f"# {name}\n\n## Current State\n\nNervous.\n", encoding="utf-8")
    if len([path for path in folder.iterdir() if path.name.lower() == "orla.md"]) < 2:
        pytest.skip("this file system folds case")
    with pytest.raises(rpg_state.RPGStateError):
        _durable(campaign, changes=[_change("characters/ORLA.md")], mutations=[_edit_state("characters/ORLA.md")])
    both = ("characters/Orla.md", "characters/orla.md")
    _durable(campaign, changes=[_change(*both)], mutations=[_edit_state(path) for path in both])
    assert all("Calm." in (folder / name).read_text(encoding="utf-8") for name in ("Orla.md", "orla.md"))


@pytest.mark.parametrize(
    ("disk", "canonical"),
    [("Characters", "characters"), ("Threads.md", "threads.md"), ("Current_State.yaml", "current_state.yaml")],
)
def test_an_odd_spelling_on_disk_does_not_block_the_writer(campaign: Path, disk: str, canonical: str) -> None:
    """Windows and macOS keep the spelling a file was first saved with, and open it under any."""

    (campaign / canonical).rename(campaign / "moving")
    (campaign / "moving").rename(campaign / disk)
    if not (campaign / canonical).exists():
        pytest.skip("this file system tells case apart")
    result = _durable(
        campaign,
        changes=[_change("characters/witness.md", "threads.md")],
        mutations=[
            _edit_state("Characters/witness.md"),
            {"path": "Threads.md", "ops": [{"op": "append", "heading": "Threads", "text": "- The dock: open."}]},
        ],
    )
    assert {"characters/witness.md", "threads.md", "current_state.yaml"} <= set(result["changed_files"])
    assert "Calm." in (campaign / "characters" / "witness.md").read_text(encoding="utf-8")


def test_two_new_notes_that_are_one_file_elsewhere_are_refused(campaign: Path) -> None:
    owners = ["characters/orla.md", "characters/Orla.md"]
    note = "# Orla\n\n## Agency Card\n\n- Tier: T1\n- Role: ferryman\n"
    change = {"id": "c", "kind": "character_state", "established_delta": "Orla arrived.", "owners": owners}
    with pytest.raises(rpg_state.RPGStateError) as refused:
        _durable(campaign, changes=[change], mutations=[{"path": path, "create_text": note} for path in owners])
    assert "one file on Windows and macOS" in str(refused.value)
    assert not (campaign / "characters" / "orla.md").exists()
