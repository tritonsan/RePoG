"""The Antigravity hook adapter: `tools/antigravity_hook.py`.

Antigravity runs each hook from the plugin folder with one camelCase event on
standard input. The adapter adds a notice at session start and the scene
capsule on the first model call for each Player message, stays silent outside
a plugin campaign, and never fails a turn: anything it cannot handle prints
`{}`.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import antigravity_hook
import launcher
import repog_runtime

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


def _event(campaign: Path, **fields: Any) -> dict[str, Any]:
    event: dict[str, Any] = {"cwd": str(campaign.parent), "conversationId": "conv-1"}
    event.update(fields)
    return event


def _text(result: dict[str, Any]) -> str:
    steps = result["injectSteps"]
    assert len(steps) == 1
    return steps[0]["systemMessage"]["systemMessage"]


def _set_runtime(campaign: Path, block: str) -> None:
    profile = campaign / "play_profile.yaml"
    profile.write_bytes(profile.read_bytes() + block.encode("utf-8"))


def _run(*args: str, stdin: bytes) -> subprocess.CompletedProcess[bytes]:
    # The command shape hooks.json uses, from the folder Antigravity runs it in.
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", "tools/antigravity_hook.py", *args],
        input=stdin,
        cwd=PLUGIN,
        capture_output=True,
        timeout=60,
    )


def test_the_fixture_is_a_ready_rpg(campaign: Path) -> None:
    assert repog_runtime.is_ready_rpg(campaign)


# ---------------------------------------------------------------------------
# Finding the campaign
# ---------------------------------------------------------------------------


def test_session_start_names_the_skill_the_engine_and_the_command(campaign: Path) -> None:
    text = _text(antigravity_hook.session_start(_event(campaign)))
    assert "This workspace holds a RePoG campaign" in text
    assert (PLUGIN / "skills" / "play" / "SKILL.md").resolve().as_posix() in text
    assert f"RePoG engine folder: {PLUGIN.resolve().as_posix()}" in text
    assert f"Run a helper from the workspace folder as: {launcher.helper_command()} <arguments>" in text


def test_hooks_stay_silent_outside_a_campaign(tmp_path: Path) -> None:
    event = {"cwd": str(tmp_path), "workspacePaths": [str(tmp_path)], "invocationNum": 0, "lastUserInput": "hi"}
    assert antigravity_hook.session_start(event) == {}
    assert antigravity_hook.pre_invocation(event) == {}
    assert not (tmp_path / "campaign").exists()


def test_a_workspace_path_or_the_campaign_folder_itself_finds_the_campaign(campaign: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    by_path = {"cwd": str(elsewhere), "workspacePaths": [7, "", str(campaign.parent)]}
    assert antigravity_hook.find_campaign(by_path) == campaign.resolve()
    assert antigravity_hook.find_campaign({"cwd": str(campaign)}) == campaign.resolve()


def test_a_workspace_with_its_own_instructions_gets_nothing(campaign: Path) -> None:
    # A standalone RePoG workspace runs its own hooks; the plugin stays out.
    (campaign.parent / "AGENTS.md").write_text("# Workspace\n", encoding="utf-8")
    (campaign.parent / "workflows").mkdir()
    assert antigravity_hook.find_campaign(_event(campaign)) is None
    assert antigravity_hook.session_start(_event(campaign)) == {}
    assert antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="x")) == {}


# ---------------------------------------------------------------------------
# The capsule
# ---------------------------------------------------------------------------


def test_the_capsule_comes_on_the_first_model_call_of_a_message_only(campaign: Path) -> None:
    first = _text(antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="I wait.")))
    assert "[formats]" in first  # a session's first capsule is full and carries the card
    # Later model calls answer the same message: tool results, not a new prompt.
    assert antigravity_hook.pre_invocation(_event(campaign, invocationNum=1, lastUserInput="I wait.")) == {}
    assert antigravity_hook.pre_invocation(_event(campaign, invocationNum=2, lastUserInput="I wait.")) == {}
    following = _text(antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="I go.")))
    assert following and "[formats]" not in following


def test_without_an_invocation_number_a_changed_message_marks_the_first_call(campaign: Path) -> None:
    assert _text(antigravity_hook.pre_invocation(_event(campaign, lastUserInput="I wait.")))
    assert antigravity_hook.pre_invocation(_event(campaign, lastUserInput="I wait.")) == {}
    assert _text(antigravity_hook.pre_invocation(_event(campaign, lastUserInput="I go.")))


def test_each_conversation_keeps_its_own_count(campaign: Path) -> None:
    assert _text(antigravity_hook.pre_invocation(_event(campaign, lastUserInput="x")))
    other = _event(campaign, conversationId="conv-2", lastUserInput="x")
    assert _text(antigravity_hook.pre_invocation(other))


def test_session_start_brings_back_the_full_capsule(campaign: Path) -> None:
    antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="a"))
    assert "[formats]" not in _text(antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="b")))
    antigravity_hook.session_start(_event(campaign))
    assert "[formats]" in _text(antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="c")))


def test_a_capsule_switched_off_or_a_campaign_not_ready_injects_nothing(campaign: Path) -> None:
    _set_runtime(campaign, "runtime:\n  scene_capsule: off\n")
    assert antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="x")) == {}
    setup = campaign / "setup_profile.yaml"
    setup.write_text(setup.read_text(encoding="utf-8").replace("ready_for_play: true", "ready_for_play: false"), encoding="utf-8")
    assert not repog_runtime.is_ready_rpg(campaign)
    # The notice still names the skill: Session 0 needs it too.
    assert _text(antigravity_hook.session_start(_event(campaign)))


def test_the_state_file_keeps_numbers_and_hashes_never_the_message(campaign: Path) -> None:
    message = "Mira'ya iskelede ne gördüğünü sorarım."
    antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput=message))
    raw = (campaign / ".repog-runtime" / antigravity_hook.STATE_FILE).read_text(encoding="utf-8")
    for word in message.split():
        assert word not in raw
    entry = json.loads(raw)["conversations"]["conv-1"]
    assert set(entry) == {"input", "invocation"}
    assert len(entry["input"]) == 16 and int(entry["input"], 16) >= 0
    assert entry["invocation"] == 0


def test_the_state_file_keeps_the_latest_conversations_only(campaign: Path) -> None:
    for number in range(antigravity_hook.CONVERSATIONS_KEEP + 5):
        antigravity_hook.first_call(campaign, _event(campaign, conversationId=f"c{number}", lastUserInput="x"))
    kept = json.loads((campaign / ".repog-runtime" / antigravity_hook.STATE_FILE).read_text(encoding="utf-8"))
    names = list(kept["conversations"])
    assert len(names) == antigravity_hook.CONVERSATIONS_KEEP
    assert names[-1] == f"c{antigravity_hook.CONVERSATIONS_KEEP + 4}" and "c0" not in names


def test_injected_text_is_capped_and_blank_text_adds_nothing() -> None:
    assert antigravity_hook._inject("   \n") == {}
    long = _text(antigravity_hook._inject("x" * (antigravity_hook.MAX_CONTEXT + 500)))
    assert len(long) == antigravity_hook.MAX_CONTEXT


# ---------------------------------------------------------------------------
# The command line, as Antigravity runs it
# ---------------------------------------------------------------------------


def test_the_hook_runs_from_the_plugin_folder(campaign: Path) -> None:
    event = json.dumps(_event(campaign, invocationNum=0, lastUserInput="Şimdi beklerim."), ensure_ascii=False)
    completed = _run("pre-invocation", stdin=b"\xef\xbb\xbf" + event.encode("utf-8"))
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.isascii()
    assert "[formats]" in _text(json.loads(completed.stdout))
    started = _run("session-start", stdin=json.dumps(_event(campaign)).encode("utf-8"))
    assert "This workspace holds a RePoG campaign" in _text(json.loads(started.stdout))


@pytest.mark.parametrize(
    ("args", "stdin"),
    [
        (("pre-invocation",), b"not json"),
        (("session-start",), b"[1, 2]"),
        (("session-start",), b"\xff\xfe broken"),
        (("unknown",), b"{}"),
        ((), b"{}"),
    ],
)
def test_anything_it_cannot_handle_prints_empty_json(args: tuple[str, ...], stdin: bytes) -> None:
    completed = _run(*args, stdin=stdin)
    assert completed.returncode == 0
    assert json.loads(completed.stdout) == {}


def test_a_capsule_that_cannot_be_built_names_the_files_to_read(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scene_capsule

    def broken(*args: Any, **kwargs: Any) -> str:
        raise KeyError("a line of the campaign")

    monkeypatch.setattr(scene_capsule, "build_capsule", broken)
    text = _text(antigravity_hook.pre_invocation(_event(campaign, invocationNum=0, lastUserInput="I wait.")))
    assert text.startswith("RePoG capsule failed (KeyError at ") and "campaign/current_state.yaml" in text
    assert "a line of the campaign" not in text
    record = json.loads((campaign / ".repog-runtime" / "hook_failures.json").read_text(encoding="utf-8"))
    assert [key.split(":")[0] for key in record] == ["scene capsule"]


def test_a_runtime_folder_that_cannot_be_made_does_not_cost_the_capsule(campaign: Path) -> None:
    shutil.rmtree(campaign / ".repog-runtime", ignore_errors=True)
    (campaign / ".repog-runtime").write_text("not a folder", encoding="ascii")
    first = _event(campaign, invocationNum=0, lastUserInput="I wait.")
    for _ in range(2):  # nothing can be remembered, so every message gets the whole capsule
        assert "[formats]" in _text(antigravity_hook.pre_invocation(first))
        assert antigravity_hook.pre_invocation({**first, "invocationNum": 1}) == {}


def test_a_step_before_the_capsule_that_fails_says_so_once_a_message(
    campaign: Path, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    import repog_runtime

    def broken(*args: Any, **kwargs: Any) -> dict[str, str]:
        raise KeyError("a line of the campaign")

    def call(number: int) -> dict[str, Any]:
        event = json.dumps(_event(campaign, invocationNum=number, lastUserInput="I wait.")).encode("utf-8")
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(event), encoding="utf-8"))
        assert antigravity_hook.main(["pre-invocation"]) == 0
        return json.loads(capsysbinary.readouterr().out)

    monkeypatch.setattr(repog_runtime, "is_ready_rpg", broken)
    text = _text(call(0))
    assert text.startswith("RePoG capsule failed (KeyError at ") and "a line of the campaign" not in text
    assert call(1) == {}  # a later model call of the same message
    ((step, entry),) = json.loads((campaign / ".repog-runtime" / "hook_failures.json").read_text(encoding="utf-8")).items()
    assert step.startswith("pre-invocation hook: KeyError at ") and entry["count"] == 2


def test_a_damaged_letter_does_not_cost_the_capsule(campaign: Path) -> None:
    event = json.dumps(_event(campaign, invocationNum=0, lastUserInput="I wait?")).encode("ascii")
    completed = _run("pre-invocation", stdin=event.replace(b"?", b"\xff"))
    assert "[formats]" in _text(json.loads(completed.stdout))


def test_a_failed_reset_does_not_cost_the_notice(campaign: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scene_capsule

    def broken(*args: Any, **kwargs: Any) -> None:
        raise OSError("held")

    monkeypatch.setattr(scene_capsule, "reset", broken)
    assert "This workspace holds a RePoG campaign" in _text(antigravity_hook.session_start(_event(campaign)))


def test_a_failing_handler_still_prints_empty_json(monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    def broken(event: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("boom")

    monkeypatch.setitem(antigravity_hook.HANDLERS, "session-start", broken)
    monkeypatch.setattr(antigravity_hook, "_event", lambda: {})
    assert antigravity_hook.main(["session-start"]) == 0
    assert json.loads(capsysbinary.readouterr().out) == {}
