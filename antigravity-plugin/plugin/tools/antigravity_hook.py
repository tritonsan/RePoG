"""Entry point for the plugin's Antigravity hooks (`hooks.json` at the plugin root).

Each subcommand reads one hook event (JSON on standard input, camelCase
fields) and prints one JSON object on standard output. It never raises and
never blocks a model call: a failing hook must not cost the Player a prompt or
a reply, so it prints `{}` when it has nothing to add. A capsule that could not
be built is replaced by the files to read instead, and every failed step is
counted in the campaign's runtime folder (`hook_failures.py`).

    session-start   SessionStart: in a workspace that holds a RePoG campaign,
                    a notice that names the play skill, the engine folder, and
                    the helper command; marks the capsule for a full refresh.
    pre-invocation  PreInvocation: on the first model call that answers a new
                    user message in a ready RPG campaign, inject the scene
                    capsule.

Antigravity runs a hook with the plugin folder as its working directory, so
the campaign is found from the event's `cwd` (the agent's working directory)
and `workspacePaths`, never from the hook's own directory. Context goes in as
`{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}`. Injected
steps stay in the conversation, so after the first full capsule each prompt
gets only what changed, the way the Claude Code prompt hook sends it; scene
changes and every twelfth prompt still get a full capsule.

A workspace that carries its own RePoG instructions (`AGENTS.md` beside a
`workflows/` folder) runs its own hooks, so this plugin adds nothing there.
The adapter stores numbers and hashes only (`antigravity_hook.json` in the
campaign's runtime folder), never the text of a message.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable

import hook_failures
import launcher


# No cap on injected text is documented; stay near the Claude Code limit the
# capsule was sized for.
MAX_CONTEXT = 12_000
STATE_FILE = "antigravity_hook.json"
CONVERSATIONS_KEEP = 20

NOTICE = (
    "This workspace holds a RePoG campaign. Before replying, read the RePoG play skill in full "
    "({skill}) unless its text is already in this conversation, then follow it, re-reading "
    "campaign/setup_profile.yaml and the routed workflow first.\n"
    "RePoG engine folder: {root}\n"
    "Run a helper from the workspace folder as: {command} <arguments>"
)


def _event() -> dict[str, Any]:
    try:
        raw = sys.stdin.buffer.read()
        value = json.loads(raw.decode("utf-8-sig", errors="replace") or "{}")
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _emit(value: dict[str, Any]) -> None:
    sys.stdout.buffer.write((json.dumps(value, ensure_ascii=True) + "\n").encode("ascii"))
    sys.stdout.flush()


def _inject(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        return {}
    return {"injectSteps": [{"systemMessage": {"systemMessage": text[:MAX_CONTEXT]}}]}


def _candidates(event: dict[str, Any]) -> list[str]:
    found: list[str] = []
    cwd = event.get("cwd")
    if isinstance(cwd, str) and cwd:
        found.append(cwd)
    paths = event.get("workspacePaths")
    if isinstance(paths, list):
        for path in paths:
            if isinstance(path, str) and path and path not in found:
                found.append(path)
    return found


def _standalone(campaign: Path) -> bool:
    project = campaign.parent
    return (project / "AGENTS.md").is_file() and (project / "workflows").is_dir()


def find_campaign(event: dict[str, Any]) -> Path | None:
    """The campaign folder of the event's workspace, or None (also for a standalone workspace)."""

    for start in _candidates(event):
        folder = Path(start)
        for candidate in (folder / "campaign", folder):
            if (candidate / "setup_profile.yaml").is_file() and (candidate / "current_state.yaml").is_file():
                campaign = candidate.resolve()
                return None if _standalone(campaign) else campaign
    return None


def _conversation(event: dict[str, Any]) -> str:
    value = event.get("conversationId")
    return value if isinstance(value, str) and value else "default"


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def notice() -> str:
    return NOTICE.format(
        skill=(launcher.PLUGIN_ROOT / "skills" / "play" / "SKILL.md").as_posix(),
        root=launcher.PLUGIN_ROOT.as_posix(),
        command=launcher.helper_command(),
    )


def session_start(event: dict[str, Any]) -> dict[str, Any]:
    campaign = find_campaign(event)
    if campaign is None:
        return {}
    # Without the reset the next capsule may only be a delta.
    with hook_failures.recorded(campaign, "capsule reset"):
        import scene_capsule

        scene_capsule.reset(campaign, _conversation(event))
    return _inject(notice())


def first_call(campaign: Path, event: dict[str, Any]) -> bool:
    """True for the first model call that answers a new user message.

    `invocationNum` counts the model calls of one execution from 0, so 0 marks
    a new user message. Without it, a changed hash of `lastUserInput` does.
    """

    import repog_runtime

    conversation = _conversation(event)
    text = event.get("lastUserInput")
    digest = hashlib.sha256((text if isinstance(text, str) else "").encode("utf-8")).hexdigest()[:16]
    invocation = _int_or_none(event.get("invocationNum"))

    path = campaign / repog_runtime.RUNTIME_DIR / STATE_FILE
    state = repog_runtime.read_json(path, {})
    conversations: dict[str, Any] = {}
    if isinstance(state, dict) and isinstance(state.get("conversations"), dict):
        conversations = dict(state["conversations"])
    entry = conversations.pop(conversation, None)
    seen = entry.get("input") if isinstance(entry, dict) else None
    first = invocation == 0 if invocation is not None else seen != digest

    conversations[conversation] = {"input": digest, "invocation": invocation}
    while len(conversations) > CONVERSATIONS_KEEP:
        conversations.pop(next(iter(conversations)))
    try:
        repog_runtime.write_json_atomic(path, {"conversations": conversations})
    except OSError:
        pass
    return first


def pre_invocation(event: dict[str, Any]) -> dict[str, Any]:
    campaign = find_campaign(event)
    if campaign is None:
        return {}
    import repog_runtime

    if not repog_runtime.is_ready_rpg(campaign) or not first_call(campaign, event):
        return {}
    settings = repog_runtime.runtime_settings(campaign)
    if settings.get("scene_capsule") != "on":
        return {}
    text = event.get("lastUserInput")
    try:
        import scene_capsule

        capsule = scene_capsule.build_capsule(
            campaign,
            text if isinstance(text, str) else "",
            session_id=_conversation(event),
            settings=settings,
        )
    except Exception as error:
        capsule = hook_failures.capsule_failed(campaign, error)
    return _inject(capsule)


HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "session-start": session_start,
    "pre-invocation": pre_invocation,
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    handler = HANDLERS.get(args[0]) if args else None
    result: dict[str, Any] = {}
    if handler is not None:
        event = _event()
        try:
            result = handler(event)
        except Exception as error:  # the turn goes on, but never as if nothing had happened
            campaign = hook_failures.folder(*_candidates(event))
            what = hook_failures.note(campaign, f"{args[0]} hook", error)
            # Later model calls of the same message have the text already.
            if campaign is not None and handler is pre_invocation and not event.get("invocationNum"):
                result = _inject(hook_failures.CAPSULE_FAILED.format(account=what))
    try:
        _emit(result)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
