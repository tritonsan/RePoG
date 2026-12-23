"""What only this edition of RePoG does: the Antigravity plugin.

RePoG ships as a workspace, a Claude Code plugin, and an Antigravity plugin.
A helper that more than one of them has is the same file in each, and
`dev/editions.py` checks that; what has to differ between hosts is here.
"""

from __future__ import annotations

from launcher import PAYLOAD_FILE, helper_command as helper_command


# `runtime:` switches of a campaign whose play profile does not set them.
# Antigravity has no hook that sees the finished reply yet, so the presentation
# lint stays off, and no background curator agent, so the GM folds due notes
# itself at the distill.
PRESENTATION_LINT = "off"
BOUNDARY_CURATOR = "inline"
BOUNDARY_CURATORS = frozenset({"inline", "off"})

# What the "sexual content" boundary row may hold. The last one is the wording
# of campaigns created before `open`.
SEXUAL_CONTENT = ("avoid", "fade before it starts", "implied", "open", "implied, no explicit description")

# The capsule's two lines about running a helper.
FORMATS = (
    "[formats] Use these call shapes; never look them up. Write the JSON with your file tool to "
    f"{PAYLOAD_FILE} (overwrite it), then run {{command}} <the rest> --input-file {PAYLOAD_FILE}, "
    "where <helper> is the shape's first word."
)
CONTINUITY_DUE = (
    "[continuity] audit due (r{revision}, last audit r{last}): before the next full distill call, run the audit "
    "yourself as workflows/distill/continuity_audit.md says ({command} packet campaign)"
)

# An always-on rule in the workspace's own `.agents/rules/` applies to this
# folder only, so the installed plugin adds nothing to other workspaces.
PROJECT_FILES = {
    ".agents/rules/repog.md": """---
trigger: always_on
---

# RePoG Campaign

This folder holds a RePoG campaign created by the RePoG plugin. Before
replying, read the RePoG `play` skill in full unless its text is already in
this conversation, then follow it. If that skill is not available, tell the
user that this campaign needs the RePoG plugin enabled.

`campaign/` is the campaign's only memory. Never record player, companion, or
user facts in this file or in any other memory.
""",
}
