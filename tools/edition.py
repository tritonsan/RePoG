"""What only this edition of RePoG does: the workspace.

RePoG ships as a workspace, a Claude Code plugin, and an Antigravity plugin.
A helper that more than one of them has is the same file in each, and
`dev/editions.py` checks that; what has to differ between hosts is here.
"""

from __future__ import annotations


# `runtime:` switches of a campaign whose play profile does not set them. The
# workspace has no curator agent of its own; a host that has one may be told
# so with `boundary_curator: background`.
PRESENTATION_LINT = "on"
BOUNDARY_CURATOR = "inline"
BOUNDARY_CURATORS = frozenset({"background", "inline", "off"})

# What the "sexual content" boundary row may hold.
SEXUAL_CONTENT = ("avoid", "fade before it starts", "implied, no explicit description")

# The capsule's two lines about running a helper.
FORMATS = "[formats] Use these call shapes; never look them up. Run each as: {command} ... --input-file - <<'JSON'"
CONTINUITY_DUE = (
    "[continuity] audit due (r{revision}, last audit r{last}): before the next full distill call, run the audit "
    "yourself as workflows/distill/continuity_audit.md says ({command} packet campaign)"
)


def helper_command(helper: str = "<helper>") -> str:
    """The command that runs one helper from the workspace root, without its arguments."""

    return f"python tools/{helper}.py"
