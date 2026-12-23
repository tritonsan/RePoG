"""What a hook step could not do, kept where someone will see it.

A hook never raises: a failing one must not cost the Player a prompt or a
reply. Without a record, though, a broken step looks exactly like a step with
nothing to say. Each failure is counted here by step and place in the code, in
`campaign/.repog-runtime/hook_failures.json`, and the user is told once about
one that keeps happening. One that has not come back for a week is forgotten.
The error's own message is left out, since it may quote a campaign record.

Only the standard library is imported: this must still work when another
module is the one that broke.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import traceback
from pathlib import Path
from typing import Any, Iterator


FILE = Path(".repog-runtime") / "hook_failures.json"
KEEP = 20
KEEP_DAYS = 7
# One failure can be a file another process held for a moment.
TELL_AT = 2
TELL_STEPS = 3
# What the GM gets in place of a capsule that could not be built.
CAPSULE_FAILED = (
    "RePoG capsule failed ({account}): nothing was checked for this prompt. In a ready RPG campaign, read "
    "campaign/current_state.yaml, the notes of the people present and of the scene's place, "
    "campaign/knowledge_boundaries.md, and campaign/directives.md before replying, then play on. "
    "It is not a matter for the Player."
)
NOTICE = (
    "RePoG skipped a background step that has failed more than once: {steps}. Play goes on without it; "
    "campaign/.repog-runtime/hook_failures.json holds the record for a bug report."
)


def folder(*bases: Any) -> Path | None:
    """The campaign folder of a project, found by name only."""

    for base in bases:
        if isinstance(base, str) and base:
            for candidate in (Path(base) / "campaign", Path(base)):
                with contextlib.suppress(OSError, ValueError):  # a path no file system takes
                    if (candidate / "setup_profile.yaml").is_file():
                        return candidate
    return None


def account(error: BaseException) -> str:
    """`TypeError at scene_capsule.py:2190`: the kind of error and the last place in these tools it passed."""

    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if Path(frame.filename).parent == Path(__file__).parent] or frames
    where = f" at {Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else ""
    return f"{type(error).__name__}{where}"


def _stamp(seconds: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def _read(path: Path) -> dict[str, dict[str, Any]]:
    """The failures of the last days. A missing or damaged record holds none; one that is busy raises OSError."""

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    since = _stamp(time.time() - KEEP_DAYS * 86_400)
    return {
        key: entry
        for key, entry in (data.items() if isinstance(data, dict) else ())
        if isinstance(entry, dict) and isinstance(entry.get("count"), int) and str(entry.get("last", "")) >= since
    }


def _write(path: Path, entries: dict[str, dict[str, Any]]) -> None:
    """Replace the record as a whole: the prompt hook and the background Stop hook may meet here."""

    path.parent.mkdir(exist_ok=True)
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        draft.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def note(campaign: Path | None, step: str, error: BaseException) -> str:
    """Count one failure of a step and return its account. Never raises."""

    what = account(error)
    if campaign is not None:
        with contextlib.suppress(Exception):
            path = Path(campaign) / FILE
            entries = _read(path)
            now = _stamp(time.time())
            entry = entries.pop(f"{step}: {what}", {"count": 0, "first": now, "told": False})
            entries[f"{step}: {what}"] = {**entry, "count": entry["count"] + 1, "last": now}
            _write(path, dict(list(entries.items())[-KEEP:]))
    return what


def capsule_failed(campaign: Path | None, error: BaseException) -> str:
    """Count a capsule that could not be built and return what the GM gets in its place."""

    return CAPSULE_FAILED.format(account=note(campaign, "scene capsule", error))


@contextlib.contextmanager
def recorded(campaign: Path | None, step: str) -> Iterator[None]:
    """Run one advisory step: when it fails, the rest goes on and the failure is counted."""

    try:
        yield
    except Exception as error:
        note(campaign, step, error)


def repeated(campaign: Path) -> list[str]:
    """Steps that failed at least twice, each with its count and last time, for the full check."""

    try:
        entries = _read(Path(campaign) / FILE)
    except OSError:
        return []
    return [
        f"{step} ({entry['count']} times, last {entry['last']})"
        for step, entry in entries.items()
        if entry["count"] >= TELL_AT
    ]


def notice(campaign: Path) -> str:
    """One line for the user about failures that keep happening and were not told yet, or ""."""

    path = Path(campaign) / FILE
    try:
        entries = _read(path)
        untold = [key for key, entry in entries.items() if entry["count"] >= TELL_AT and not entry.get("told")]
        named = untold[:TELL_STEPS]  # the rest wait for the next prompt
        if not named:
            return ""
        for key in named:
            entries[key]["told"] = True
        _write(path, entries)
    except OSError:
        return ""  # it could not be marked as told, and would come back on every prompt
    return NOTICE.format(steps="; ".join(named))
