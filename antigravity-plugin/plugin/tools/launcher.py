"""How the agent runs a bundled helper on Antigravity.

The plugin is installed outside the workspace, so every helper call names its
script by absolute path, and every JSON payload goes through a file in the
campaign's runtime folder instead of a shell heredoc: Antigravity runs
commands in PowerShell on Windows and in a POSIX shell elsewhere, and a file
keeps apostrophes and quotes in prose safe in both.

    python -X utf8 -B "<plugin>/tools/<helper>.py" <arguments> --input-file campaign/.repog-runtime/payload.json

`-X utf8` keeps files, pipes, and the console in UTF-8 whatever the Windows
code page is; `-B` writes no bytecode into the read-only plugin folder.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
TOOLS = PLUGIN_ROOT / "tools"
PAYLOAD_FILE = "campaign/.repog-runtime/payload.json"


def python_command() -> str:
    """The Python that runs this code: its bare name when PATH finds the same interpreter, else its path."""

    try:
        current = Path(sys.executable).resolve() if sys.executable else None
    except OSError:
        current = None
    if current is None:
        return "python"
    for name in ("python", "python3"):
        found = shutil.which(name)
        try:
            if found and Path(found).resolve() == current:
                return name
        except OSError:
            continue
    return f'"{current.as_posix()}"'


def helper_command(helper: str = "<helper>") -> str:
    """The command that runs one helper from the workspace folder, without its arguments."""

    return f'{python_command()} -X utf8 -B "{TOOLS.as_posix()}/{helper}.py"'
