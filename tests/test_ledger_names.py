"""Ledger lines in the template's own format ("- `Name | type | ...`") name their entity."""

from __future__ import annotations

from pathlib import Path

import check_state
import rpg_state

LEDGER = "# Creation Ledger\n\n## Active Creations\n\n- `Hal Brenner | npc | T1 | the quay | boatman | - | - | none yet | active`\n"


def test_the_full_check_finds_a_backticked_ledger_entry(tmp_path: Path) -> None:
    (tmp_path / "creation_ledger.md").write_text(LEDGER, encoding="utf-8")
    assert check_state._ledger_contains(tmp_path, "Hal Brenner")
    assert not check_state._ledger_contains(tmp_path, "Brenner")


def test_name_warnings_read_the_name_without_its_backtick(tmp_path: Path) -> None:
    (tmp_path / "creation_ledger.md").write_text(LEDGER, encoding="utf-8")
    names = rpg_state._known_names(tmp_path, exclude="", own_title="Someone Else")
    assert "Hal Brenner" in names
    assert not any(name.startswith("`") for name in names)
