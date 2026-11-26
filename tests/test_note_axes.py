"""The writer's early note check counts a campaign's own declared stat axes, not the default eight."""

from __future__ import annotations

import re
from pathlib import Path

import rpg_state

TEMPLATE = Path(__file__).resolve().parents[1] / "plugin" / "templates" / "campaign"
AXES = ["Survey", "Tidecraft", "Listening", "Nerve", "Barter", "Hands"]


def test_note_findings_use_the_declared_axes(tmp_path: Path) -> None:
    for name in ("current_state.yaml", "play_profile.yaml"):
        (tmp_path / name).write_bytes((TEMPLATE / name).read_bytes())
    rules = (TEMPLATE / "rules.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    declared = "\n".join(f"- {axis}: what {axis.lower()} covers" for axis in AXES)
    # The accepted set replaces the section's guidance, as Session 0 records it.
    rules = re.sub(r"(?ms)^### Declared Stat Axes\n.*?(?=^#)", f"### Declared Stat Axes\n\n{declared}\n\n", rules, count=1)
    import check_state

    assert check_state._declared_stat_axes(tmp_path) == [] and rules.count("- Survey:") == 1
    (tmp_path / "rules.md").write_text(rules, encoding="utf-8")
    profile = (tmp_path / "play_profile.yaml").read_text(encoding="utf-8")
    (tmp_path / "play_profile.yaml").write_text(
        profile.replace("resolution_grounding: fictional", "resolution_grounding: numeric", 1), encoding="utf-8")
    note = (TEMPLATE / "characters" / "_template.md").read_text(encoding="utf-8").replace(
        "- Axis: value", "\n".join(f"- {axis}: 2" for axis in AXES), 1).replace("Tier: T1/T2/T3", "Tier: T2", 1)
    findings = rpg_state._note_findings(tmp_path, "characters/someone.md", note)
    assert not any("mechanic_stat_count" in f["message"] for f in findings), findings
