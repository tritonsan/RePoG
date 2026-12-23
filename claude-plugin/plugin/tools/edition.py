"""What only this edition of RePoG does: the Claude Code plugin.

RePoG ships as a workspace, a Claude Code plugin, and an Antigravity plugin.
A helper that more than one of them has is the same file in each, and
`dev/editions.py` checks that; what has to differ between hosts is here.
"""

from __future__ import annotations

import json
from pathlib import Path


# `runtime:` switches of a campaign whose play profile does not set them.
PRESENTATION_LINT = "on"
BOUNDARY_CURATOR = "background"
BOUNDARY_CURATORS = frozenset({"background", "inline", "off"})

# What the "sexual content" boundary row may hold. The last one is the wording
# of campaigns created before `open`.
SEXUAL_CONTENT = ("avoid", "fade before it starts", "implied", "open", "implied, no explicit description")

# The capsule's two lines about running a helper.
FORMATS = "[formats] Use these call shapes; never look them up. Run each as: {command} ... --input-file - <<'JSON'"
CONTINUITY_DUE = (
    "[continuity] audit due (r{revision}, last audit r{last}): run {command} packet campaign "
    "and launch repog:repog-continuity-auditor in the background with its JSON as the prompt; do not wait"
)


def helper_command(helper: str = "<helper>") -> str:
    """The command that runs one helper, without its arguments."""

    launcher = Path(__file__).resolve().parents[1] / "scripts" / "repog.sh"
    return f'sh "{launcher.as_posix()}" {helper}'


# The files that make Claude Code treat a project folder as a RePoG campaign.
# Auto memory would keep a second, consent-free memory of the player outside
# campaign/. The output style is the plugin's, named `<plugin>:<style>`.
PROJECT_FILES = {
    ".claude/settings.json": json.dumps(
        {
            "$schema": "https://json.schemastore.org/claude-code-settings.json",
            "autoMemoryEnabled": False,
            "outputStyle": "repog:RePoG",
        },
        indent=2,
    )
    + "\n",
    "CLAUDE.md": """# RePoG Campaign

This folder holds a RePoG campaign created by the RePoG plugin. Before
replying, load the `repog:play` skill and follow it. If that skill is not
available, tell the user that this campaign needs the RePoG plugin enabled.

`campaign/` is the campaign's only memory. Never record player, companion, or
user facts in this file.
""",
}
