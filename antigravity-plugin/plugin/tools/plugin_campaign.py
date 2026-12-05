"""Create a blank RePoG campaign folder for the Antigravity plugin.

The plugin keeps the engine in its install folder and each campaign in the
player's own workspace folder.  ``init`` copies the bundled blank campaign
template into ``<project>/campaign`` and, when it is missing, adds one small
workspace rule (``.agents/rules/repog.md``) that points every later
conversation in that folder at RePoG.  It never overwrites an existing file or
campaign; a rule file that already exists is reported under ``skipped``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "campaign"

# An always-on rule in the workspace's own `.agents/rules/` applies to this
# folder only, so the installed plugin adds nothing to other workspaces.
WORKSPACE_RULE = """---
trigger: always_on
---

# RePoG Campaign

This folder holds a RePoG campaign created by the RePoG plugin. Before
replying, read the RePoG `play` skill in full unless its text is already in
this conversation, then follow it. If that skill is not available, tell the
user that this campaign needs the RePoG plugin enabled.

`campaign/` is the campaign's only memory. Never record player, companion, or
user facts in this file or in any other memory.
"""


class CampaignError(Exception):
    def __init__(self, category: str, reason: str) -> None:
        super().__init__(reason)
        self.category = category


def _write_new(path: Path, text: str) -> bool:
    """Create `path` with `text`; leave an existing file untouched."""

    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except FileExistsError:
        return False
    return True


def init_campaign(project: Path, *, template: Path = TEMPLATE) -> dict[str, Any]:
    project = Path(project).resolve()
    if not project.is_dir():
        raise CampaignError("project_missing", f"project folder does not exist: {project}")
    if not (template / "setup_profile.yaml").is_file():
        raise CampaignError("template_missing", f"blank campaign template is missing: {template}")
    target = project / "campaign"
    if target.exists() or target.is_symlink():
        raise CampaignError("campaign_exists", "this folder already holds a campaign/ folder")

    # Copy beside the target, then rename, so an interrupted copy never leaves
    # a partial campaign/ behind.
    staging = Path(tempfile.mkdtemp(prefix=".repog-campaign-", dir=project))
    try:
        shutil.copytree(template, staging / "campaign")
        (staging / "campaign").rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    # The campaign is complete at this point; the rule only helps
    # Antigravity, so one that exists already or cannot be written is skipped.
    created, skipped = ["campaign/"], []
    project_files = ((".agents/rules/repog.md", WORKSPACE_RULE),)
    for relative, text in project_files:
        path = project / relative
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            written = _write_new(path, text)
        except OSError:
            written = False
        (created if written else skipped).append(relative)
    return {
        "ok": True,
        "project": str(project),
        "campaign": str(target),
        "created": created,
        "skipped": skipped,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="Create campaign/ from the blank template")
    init.add_argument("project", help="Project folder that will hold campaign/")
    args = parser.parse_args(argv)
    try:
        result = init_campaign(Path(args.project))
    except CampaignError as exc:
        result = {"ok": False, "failure_category": exc.category, "failure_reason": str(exc)}
        exit_code = 2
    except OSError as exc:
        result = {"ok": False, "failure_category": "io_error", "failure_reason": str(exc)}
        exit_code = 2
    else:
        exit_code = 0
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
