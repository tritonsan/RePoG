from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import hook_entry
import hook_failures


PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


@pytest.fixture(autouse=True)
def _no_project_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)


def _run(handler: str, event: dict, capsysbinary: pytest.CaptureFixture[bytes], monkeypatch: pytest.MonkeyPatch) -> bytes:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(event).encode("utf-8")), encoding="utf-8"))
    assert hook_entry.main([handler]) == 0
    return capsysbinary.readouterr().out


def _transcript(tmp_path: Path, prompt: str, reply: str) -> Path:
    rows = [
        {"type": "user", "uuid": "u-1", "timestamp": "2026-10-20T10:00:00Z", "message": {"role": "user", "content": prompt}},
        {
            "type": "assistant",
            "timestamp": "2026-10-20T10:00:05Z",
            "message": {"id": "m1", "role": "assistant", "content": [{"type": "text", "text": reply}]},
        },
    ]
    path = tmp_path / "session.jsonl"
    path.write_bytes(("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n").encode("utf-8"))
    return path


def test_prompt_hook_injects_a_hidden_capsule(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    out = _run(
        "prompt",
        {"hook_event_name": "UserPromptSubmit", "cwd": str(tmp_path), "session_id": "s-1", "prompt": "I ask the Witness."},
        capsysbinary,
        monkeypatch,
    )
    envelope = json.loads(out.decode("ascii"))
    context = envelope["hookSpecificOutput"]["additionalContext"]
    assert envelope["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "RePoG capsule" in context and len(context) <= hook_entry.MAX_CONTEXT


def test_prompt_hook_is_silent_outside_a_campaign_or_when_off(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert _run("prompt", {"cwd": str(elsewhere), "prompt": "hi"}, capsysbinary, monkeypatch) == b""
    profile = campaign / "play_profile.yaml"
    profile.write_bytes(profile.read_bytes() + b"runtime:\n  scene_capsule: off\n")
    assert _run("prompt", {"cwd": str(tmp_path), "prompt": "hi"}, capsysbinary, monkeypatch) == b""


def test_prompt_hook_applies_settled_staged_curation(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    note = campaign / "characters" / "witness.md"
    folder = campaign / ".repog-runtime" / "curation"
    folder.mkdir(parents=True)
    staged = folder / "fold-1.json"
    staged.write_bytes(
        json.dumps(
            {
                "curation_id": "fold-1",
                "base_revision": 0,
                "reason": "tidy the current state",
                "base_hashes": {"characters/witness.md": hashlib.sha256(note.read_bytes()).hexdigest()},
                "mutations": [
                    {
                        "path": "characters/witness.md",
                        "ops": [{"op": "replace_section", "heading": "Current State", "text": "Talking freely."}],
                    }
                ],
            }
        ).encode("utf-8")
    )
    past = time.time() - 60
    os.utime(staged, (past, past))

    _run("prompt", {"cwd": str(tmp_path), "session_id": "s-1", "prompt": "Go on."}, capsysbinary, monkeypatch)

    assert "Talking freely." in note.read_text(encoding="utf-8")
    assert (folder / "applied" / "fold-1.json").exists()


def test_stop_hook_writes_lint_and_remembers_names(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    transcript = _transcript(tmp_path, "I wait at the dock.", "The Witness looks up. Saving the scene.")
    out = _run(
        "stop",
        {
            "hook_event_name": "Stop",
            "cwd": str(tmp_path),
            "session_id": "s-2",
            "transcript_path": str(transcript),
            "last_assistant_message": "The Witness looks up. Saving the scene.",
        },
        capsysbinary,
        monkeypatch,
    )
    assert out == b""
    assert (campaign / ".repog-runtime" / "lint_last.json").exists()
    # The next prompt's capsule includes the person the reply named, even though
    # the prompt itself does not mention them.
    capsule = json.loads(
        _run("prompt", {"cwd": str(tmp_path), "session_id": "s-2", "prompt": "I wait."}, capsysbinary, monkeypatch)
    )["hookSpecificOutput"]["additionalContext"]
    assert "Witness (mentioned)" in capsule


def test_session_start_marks_a_full_capsule(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    event = {"cwd": str(tmp_path), "session_id": "s-3", "prompt": "Hello."}
    _run("prompt", event, capsysbinary, monkeypatch)
    _run("prompt", event, capsysbinary, monkeypatch)
    assert _run("session-start", {"cwd": str(tmp_path), "session_id": "s-3", "source": "clear"}, capsysbinary, monkeypatch) == b""
    context = json.loads(_run("prompt", event, capsysbinary, monkeypatch))["hookSpecificOutput"]["additionalContext"]
    assert "[cast]" in context or "[language]" in context


@pytest.mark.parametrize(
    ("tool", "tool_input", "allowed"),
    [
        ("Write", {"file_path": "{campaign}/.repog-runtime/curation/fold-2.json", "content": "{}"}, True),
        ("Write", {"file_path": "{campaign}/characters/witness.md", "content": "x"}, False),
        ("Edit", {"file_path": "{campaign}/.repog-runtime/curation/fold-2.json"}, False),
        ("Bash", {"command": "rm -rf campaign"}, False),
    ],
)
def test_pretool_guard_confines_the_curator(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch, tool, tool_input, allowed) -> None:
    resolved = {key: value.replace("{campaign}", str(campaign)) for key, value in tool_input.items()}
    event = {"cwd": str(tmp_path), "agent_type": "repog:repog-curator", "tool_name": tool, "tool_input": resolved}
    out = _run("pretool", event, capsysbinary, monkeypatch)
    if allowed:
        assert out == b""
    else:
        decision = json.loads(out)["hookSpecificOutput"]
        assert decision["permissionDecision"] == "deny" and "staging file" in decision["permissionDecisionReason"]


def test_pretool_guard_ignores_the_main_session(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    event = {"cwd": str(tmp_path), "tool_name": "Write", "tool_input": {"file_path": str(campaign / "x.md")}}
    assert _run("pretool", event, capsysbinary, monkeypatch) == b""


def test_unknown_handler_and_garbage_input_stay_silent(capsysbinary, monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"\xff not json"), encoding="utf-8"))
    assert hook_entry.main(["prompt"]) == 0
    assert hook_entry.main(["no-such-hook"]) == 0
    assert capsysbinary.readouterr().out == b""


# ---------------------------------------------------------------------------
# The shell wrappers, as Claude Code runs them
# ---------------------------------------------------------------------------

SH = shutil.which("sh")


def _script(name: str, event: dict, project: Path) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project), "CLAUDE_PLUGIN_ROOT": str(PLUGIN)}
    return subprocess.run(
        [SH, str(PLUGIN / "scripts" / name)],
        input=json.dumps(event).encode("utf-8"),
        capture_output=True,
        env=env,
        cwd=str(project),
        timeout=60,
    )


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_shell_wrappers_end_to_end(campaign: Path, tmp_path: Path) -> None:
    prompt = _script("prompt-hook.sh", {"cwd": str(tmp_path), "session_id": "s-9", "prompt": "Hi."}, tmp_path)
    assert prompt.returncode == 0
    assert "RePoG capsule" in json.loads(prompt.stdout)["hookSpecificOutput"]["additionalContext"]

    guard = _script(
        "pretool-guard.sh",
        {"cwd": str(tmp_path), "agent_type": "repog-curator", "tool_name": "Bash", "tool_input": {"command": "ls"}},
        tmp_path,
    )
    assert guard.returncode == 0 and json.loads(guard.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    plain = _script("pretool-guard.sh", {"cwd": str(tmp_path), "tool_name": "Bash"}, tmp_path)
    assert plain.returncode == 0 and plain.stdout == b""

    start = _script("session-start.sh", {"cwd": str(tmp_path), "session_id": "s-9", "source": "startup"}, tmp_path)
    assert start.returncode == 0 and b"repog:play" in start.stdout
    assert b"Locked persistence order" not in start.stdout


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_session_start_after_a_compaction_prints_the_reminder_the_notice_and_the_capsule(campaign: Path, tmp_path: Path) -> None:
    (campaign / "storytelling.md").write_bytes("# Storytelling\n\n## Örnek Anlatım\n\nSis limanı yutuyor.\n".encode("utf-8"))
    result = _script("session-start.sh", {"cwd": str(tmp_path), "session_id": "s-9", "source": "compact"}, tmp_path)
    lines = result.stdout.decode("utf-8").splitlines()
    assert result.returncode == 0 and "repog:play" in lines[0]
    assert lines[1:5] == [
        "Accepted style samples (storytelling.md): calibrate the voice to them; never copy their wording.",
        "## Örnek Anlatım",
        "Sis limanı yutuyor.",
        "Persistence order: reads and rolls, one commit, then the whole reply as the turn's last message; "
        "follow it, not any order rule from the summary.",
    ]
    assert lines[5].startswith("RePoG capsule")


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_shell_wrappers_are_silent_outside_a_campaign(tmp_path: Path) -> None:
    for name in ("prompt-hook.sh", "stop-hook.sh", "session-start.sh", "pretool-guard.sh"):
        result = _script(name, {"cwd": str(tmp_path), "prompt": "hi"}, tmp_path)
        assert result.returncode == 0 and result.stdout == b"", name


def test_hooks_json_uses_plugin_root_paths_only() -> None:
    config = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    commands = [hook["command"] for event in config["hooks"].values() for group in event for hook in group["hooks"]]
    assert set(config["hooks"]) == {"SessionStart", "UserPromptSubmit", "Stop", "PreToolUse"}
    for command in commands:
        assert command.startswith('sh "${CLAUDE_PLUGIN_ROOT}/scripts/') and command.endswith('.sh"')
    stop = config["hooks"]["Stop"][0]["hooks"][0]
    assert stop.get("async") is True
    for script in (PLUGIN / "scripts").glob("*.sh"):
        assert b"\r" not in script.read_bytes(), script.name


def test_last_turn_reads_a_turn_longer_than_the_first_window(tmp_path: Path) -> None:
    import repog_runtime

    big_result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * 3_000_000}]}}
    rows = [
        {"type": "user", "uuid": "u-1", "message": {"content": "The long question."}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Thinking aloud."}]}},
        big_result,
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "The answer."}]}},
    ]
    path = tmp_path / "long.jsonl"
    path.write_bytes(("\n".join(json.dumps(row) for row in rows) + "\n").encode("utf-8"))
    turn = repog_runtime.last_turn(path)
    assert turn is not None and turn["prompt"] == "The long question."
    assert turn["assistant_texts"] == ["Thinking aloud.", "The answer."]


def test_last_turn_keeps_rows_holding_raw_line_separators(tmp_path: Path) -> None:
    import repog_runtime

    # Claude Code writes U+2028, U+2029, and U+0085 raw inside JSON strings;
    # a row cut at one of them would hide this turn behind the previous one.
    rows = [
        {"type": "user", "uuid": "u-0", "message": {"content": "The earlier question."}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "The earlier answer."}]}},
        {"type": "user", "uuid": "u-1", "message": {"content": "A pasted line\u2028and its second half."}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "The reply\u2029goes on\u0085here."}]}},
    ]
    path = tmp_path / "separators.jsonl"
    path.write_bytes(("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n").encode("utf-8"))
    turn = repog_runtime.last_turn(path)
    assert turn is not None and turn["prompt_uuid"] == "u-1"
    assert turn["assistant_texts"] == ["The reply\u2029goes on\u0085here."]


def test_runtime_writes_wait_for_a_reader_that_holds_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import repog_runtime

    real_replace = os.replace
    refused: list[str] = []

    def busy_once(source, target):  # Windows: the prompt hook is reading the file
        if Path(target).name not in refused:
            refused.append(Path(target).name)
            raise PermissionError(13, "Access is denied", str(target))
        return real_replace(source, target)

    monkeypatch.setattr(os, "replace", busy_once)
    repog_runtime.write_json_atomic(tmp_path / "lint_last.json", {"summary": "clean"})
    repog_runtime.append_jsonl(tmp_path / "lint_history.jsonl", {"words": 3})

    assert refused == ["lint_last.json", "lint_history.jsonl"]
    assert json.loads((tmp_path / "lint_last.json").read_text(encoding="utf-8")) == {"summary": "clean"}
    assert repog_runtime.read_jsonl(tmp_path / "lint_history.jsonl") == [{"words": 3}]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["lint_history.jsonl", "lint_last.json"]


def test_plugin_files_stay_within_the_directory_limits() -> None:
    files = [path for path in PLUGIN.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert len(files) < 512
    oversized = [path.relative_to(PLUGIN).as_posix() for path in files if path.stat().st_size >= 256 * 1024]
    assert oversized == []


REAL_PYTHON = f'exec "{Path(sys.executable).as_posix()}" "$@"'


def _fake_python(folder: Path, name: str, body: str) -> None:
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(f"#!/bin/sh\n{body}\n".encode("ascii"))
    path.chmod(0o755)


def _launch(tmp_path: Path, *args: str, fakes: Path) -> subprocess.CompletedProcess[bytes]:
    path = os.pathsep.join([str(fakes), str(Path(sys.executable).parent), os.environ["PATH"]])
    return subprocess.run(
        [SH, str(PLUGIN / "scripts" / "repog.sh"), *args],
        input=b'{"kind": "from-stdin"}',
        capture_output=True,
        env={**os.environ, "PATH": path},
        cwd=str(tmp_path),
        timeout=60,
    )


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
@pytest.mark.parametrize("stub", ["exit 1", "exit 126", "echo pyenv: python3: command not found >&2; exit 127"])
def test_the_launcher_passes_a_python_that_cannot_start_and_keeps_the_input(tmp_path: Path, stub: str) -> None:
    fakes = tmp_path / "fakes"
    _fake_python(fakes, "python3", stub)
    # The next candidate still gets the whole input, and its own exit status counts.
    _fake_python(fakes, "python", REAL_PYTHON)
    result = _launch(tmp_path, "rpg_state", str(tmp_path / "missing"), "commit-durable", "--input-file", "-", fakes=fakes)
    answer = json.loads(result.stdout)
    assert result.returncode == 2 and answer["ok"] is False
    assert answer["failure_category"] == "campaign_invalid", answer


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_launcher_starts_python_once_for_a_working_helper(campaign: Path, tmp_path: Path) -> None:
    fakes = tmp_path / "fakes"
    _fake_python(fakes, "python3", f'echo start >> "{(tmp_path / "starts").as_posix()}"\n{REAL_PYTHON}')
    result = _launch(tmp_path, "rpg_state", str(campaign), "template", "--kind", "checkpoint", fakes=fakes)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "starts").read_text(encoding="ascii").split() == ["start"]


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_launcher_needs_no_standard_input(campaign: Path) -> None:
    command = [SH, "-c", 'sh "$1" rpg_state "$2" template --kind checkpoint <&-', "sh"]
    result = subprocess.run(
        [*command, (PLUGIN / "scripts" / "repog.sh").as_posix(), campaign.as_posix()], capture_output=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["payload"]["expected_continuity_revision"] == 0


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_launcher_asks_an_old_python_only_once(campaign: Path, tmp_path: Path) -> None:
    code = "import runpy, sys; sys.version_info = (3, 9, 6); runpy.run_path(sys.argv[1])"
    assert subprocess.run([sys.executable, "-c", code, str(PLUGIN / "tools" / "start.py")]).returncode == 86
    fakes = tmp_path / "fakes"
    _fake_python(fakes, "python3", f'echo old >> "{(tmp_path / "starts").as_posix()}"\nexit 86')
    _fake_python(fakes, "python", REAL_PYTHON)
    result = _launch(tmp_path, "rpg_state", str(campaign), "template", "--kind", "checkpoint", fakes=fakes)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "starts").read_text(encoding="ascii").split() == ["old"]


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_launcher_skips_the_store_alias_but_not_a_real_python_after_it(campaign: Path, tmp_path: Path) -> None:
    store, fakes = tmp_path / "WindowsApps", tmp_path / "with space"
    _fake_python(store, "python3", f'echo store >> "{(tmp_path / "starts").as_posix()}"\nexit 1')
    _fake_python(fakes, "python3", f'echo real >> "{(tmp_path / "starts").as_posix()}"\n{REAL_PYTHON}')
    path = os.pathsep.join([str(store), str(fakes), os.environ["PATH"]])
    result = subprocess.run(
        [SH, str(PLUGIN / "scripts" / "repog.sh"), "rpg_state", str(campaign), "template", "--kind", "checkpoint"],
        capture_output=True, env={**os.environ, "PATH": path}, cwd=str(tmp_path), timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "starts").read_text(encoding="ascii").split() == ["real"]


SAVE = {
    "operation_id": "t-1",
    "expected_continuity_revision": 0,
    "boundary": "ordinary",
    "cause": "The Witness calmed down.",
    "resume_impact": "Keep it.",
    "changes": [{"id": "c", "kind": "npc_state", "established_delta": "Calm now.", "owners": ["characters/witness.md"]}],
    "mutations": [
        {"path": "characters/witness.md", "ops": [{"op": "replace_section", "heading": "Current State", "text": "Calm."}]}
    ],
}


def _saved(campaign: Path) -> bool:
    return "continuity_revision: 1" in (campaign / "current_state.yaml").read_text(encoding="utf-8")


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
@pytest.mark.parametrize("name", ["TERM", "HUP"])
def test_a_stopped_launcher_takes_its_helper_with_it(campaign: Path, tmp_path: Path, name: str) -> None:
    """A save that was called off must not land a moment later."""

    (tmp_path / "payload.json").write_text(json.dumps(SAVE), encoding="utf-8")
    script = (
        'input() { while [ ! -f go ]; do sleep 0.1; done; cat payload.json; }\n'
        'input | sh "$1" rpg_state campaign commit-durable --input-file - >answer.json 2>/dev/null &\n'
        "launcher=$!\n"
        f'[ -n "$2" ] && {{ sleep 1; kill -{name} "$launcher"; sleep 0.5; }}\n'
        ": >go\n"
        "wait\n"
        "sleep 0.5\n"
    )

    def run(stop: str) -> bool:
        (tmp_path / "go").unlink(missing_ok=True)
        command = [SH, "-c", script, "sh", (PLUGIN / "scripts" / "repog.sh").as_posix(), stop]
        subprocess.run(command, capture_output=True, cwd=str(tmp_path), timeout=60)
        return _saved(campaign)

    assert not run("stop")
    assert run("")  # and the same save lands when nothing stops it


@pytest.mark.skipif(os.name == "nt", reason="Windows sends no such signals")
@pytest.mark.parametrize("name", ["SIGINT", "SIGQUIT"])
def test_a_key_that_stops_the_launcher_stops_its_helper_too(campaign: Path, name: str) -> None:
    """A shell without job control starts its helper deaf to both keys, so the launcher has to pass them on."""

    command = [SH, str(PLUGIN / "scripts" / "repog.sh"), "rpg_state", str(campaign), "commit-durable", "--input-file", "-"]
    launcher = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(1)
    launcher.send_signal(getattr(signal, name))
    launcher.communicate(json.dumps(SAVE).encode("utf-8"), timeout=60)
    assert launcher.returncode and not _saved(campaign)


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_launcher_reports_a_missing_python_and_a_bad_helper(tmp_path: Path) -> None:
    fakes = tmp_path / "fakes"
    for name in ("python3", "python", "py"):
        _fake_python(fakes, name, "exit 1")
    missing = _launch(tmp_path, "rpg_state", "--help", fakes=fakes)
    assert missing.returncode == 127 and json.loads(missing.stdout)["failure_category"] == "python_missing"
    for name in ("no_such_helper", "../evil", ""):
        bad = _launch(tmp_path, name, fakes=fakes)
        assert bad.returncode == 2 and json.loads(bad.stdout)["failure_category"] == "helper_invalid"


# ---------------------------------------------------------------------------
# A step that breaks is counted and told, never passed over in silence
# ---------------------------------------------------------------------------


def _failures(campaign: Path) -> dict:
    return json.loads((campaign / ".repog-runtime" / "hook_failures.json").read_text(encoding="utf-8"))


def _broken(*args, **kwargs):
    raise KeyError("a line of the campaign")


def test_a_capsule_that_cannot_be_built_says_so_and_tells_the_user_once(
    campaign: Path, tmp_path: Path, capsysbinary, monkeypatch
) -> None:
    import scene_capsule

    monkeypatch.setattr(scene_capsule, "_load_notes", _broken)
    event = {"cwd": str(tmp_path), "session_id": "s-1", "prompt": "I wait."}
    answers = [json.loads(_run("prompt", event, capsysbinary, monkeypatch)) for _ in range(3)]
    for answer in answers:
        context = answer["hookSpecificOutput"]["additionalContext"]
        assert context.startswith("RePoG capsule failed (KeyError at ")
        assert "current_state.yaml" in context and "knowledge_boundaries.md" in context
        assert "a line of the campaign" not in json.dumps(answer)
    # The first failure may be a passing one; the second is told, and only once.
    assert ["systemMessage" in answer for answer in answers] == [False, True, False]
    assert "scene capsule: KeyError" in answers[1]["systemMessage"]
    (entry,) = _failures(campaign).values()
    assert entry["count"] == 3 and entry["told"] is True
    assert "a line of the campaign" not in (campaign / ".repog-runtime" / "hook_failures.json").read_text(encoding="utf-8")


def test_a_capsule_section_that_cannot_be_read_is_counted(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    import scene_capsule

    monkeypatch.setattr(scene_capsule, "_place_lines", _broken)
    out = _run("prompt", {"cwd": str(tmp_path), "session_id": "s-1", "prompt": "I wait."}, capsysbinary, monkeypatch)
    assert "[place] could not be read this turn." in json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert [key.split(":")[0] for key in _failures(campaign)] == ["capsule place"]


def test_one_fault_that_meets_two_people_counts_once(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    import scene_capsule

    state = (campaign / "current_state.yaml").read_text(encoding="utf-8")
    present = state.replace("  present_npcs: []", "  present_npcs: [Witness, Courier]")
    assert present != state
    (campaign / "current_state.yaml").write_text(present, encoding="utf-8")
    monkeypatch.setattr(scene_capsule, "_member_block", _broken)
    out = _run("prompt", {"cwd": str(tmp_path), "session_id": "s-1", "prompt": "I wait."}, capsysbinary, monkeypatch)
    assert out.count(b"could not be read this turn") == 2 and "systemMessage" not in json.loads(out)
    assert [entry["count"] for entry in _failures(campaign).values()] == [1]


def test_waiting_for_another_save_is_no_failure(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    import curation
    import rpg_state

    def fail(category: str):
        def commit(*args, **kwargs):
            raise rpg_state.RPGStateError(category, "another save holds the campaign")

        return commit

    monkeypatch.setattr(curation, "list_staged", lambda campaign: [Path("fold.json")])
    event = {"cwd": str(tmp_path), "session_id": "s-1", "prompt": "I wait."}
    monkeypatch.setattr(rpg_state, "commit_curation", fail("transaction_busy"))
    for _ in range(3):
        assert "systemMessage" not in json.loads(_run("prompt", event, capsysbinary, monkeypatch))
    assert not (campaign / ".repog-runtime" / "hook_failures.json").exists()
    monkeypatch.setattr(rpg_state, "commit_curation", fail("recovery_required"))
    told = ["systemMessage" in json.loads(_run("prompt", event, capsysbinary, monkeypatch)) for _ in range(2)]
    assert told == [False, True]


def test_every_failing_step_is_named_before_it_counts_as_told(campaign: Path) -> None:
    steps = ["one", "two", "three", "four", "five"]
    for step in steps * 2:
        hook_failures.note(campaign, step, KeyError("x"))
    notices = [hook_failures.notice(campaign) for _ in range(3)]
    assert [sum(f"{step}: KeyError" in text for step in steps) for text in notices] == [3, 2, 0] and notices[2] == ""


def test_a_failure_of_last_month_or_a_damaged_entry_says_nothing_about_today(campaign: Path) -> None:
    path = campaign / hook_failures.FILE
    hook_failures.note(campaign, "scene capsule", KeyError("x"))
    ((key, entry),) = _failures(campaign).items()
    path.write_text(
        json.dumps(
            {
                key: {**entry, "count": "many"},
                "old: KeyError": {**entry, "count": 9, "last": "2020-01-01T00:00:00Z"},
                "undated: KeyError": {"count": 9},
            }
        ),
        encoding="utf-8",
    )
    assert hook_failures.notice(campaign) == "" and hook_failures.repeated(campaign) == []
    hook_failures.note(campaign, "scene capsule", KeyError("x"))
    assert {name: held["count"] for name, held in _failures(campaign).items()} == {key: 1}


def test_hooks_that_fail_at_the_same_time_leave_a_whole_record(campaign: Path) -> None:
    """The prompt hook and the background Stop hook may both be writing it."""

    hook_failures.note(campaign, "earlier", KeyError("x"))
    code = (
        "import sys, pathlib; sys.path.insert(0, sys.argv[1]); import hook_failures\n"
        "for _ in range(25): hook_failures.note(pathlib.Path(sys.argv[2]), sys.argv[3], KeyError('x'))"
    )
    writers = [
        subprocess.Popen([sys.executable, "-B", "-c", code, str(PLUGIN / "tools"), str(campaign), f"step {number}"])
        for number in range(3)
    ]
    while any(writer.poll() is None for writer in writers):
        with contextlib.suppress(OSError):  # not there for a moment is fine; half a record is not
            _failures(campaign)
    assert any(key.startswith("earlier") for key in _failures(campaign))
    assert not list((campaign / ".repog-runtime").glob("*.tmp"))


def test_a_failing_lint_does_not_cost_the_names_and_is_told_at_the_next_prompt(
    campaign: Path, tmp_path: Path, capsysbinary, monkeypatch
) -> None:
    import presentation_lint

    monkeypatch.setattr(presentation_lint, "lint_reply", _broken)
    transcript = _transcript(tmp_path, "I wait at the dock.", "The Witness looks up.")
    event = {"cwd": str(tmp_path), "session_id": "s-2", "transcript_path": str(transcript)}
    for _ in range(2):
        assert _run("stop", event, capsysbinary, monkeypatch) == b""
    answer = json.loads(_run("prompt", {**event, "prompt": "I wait."}, capsysbinary, monkeypatch))
    assert "Witness (mentioned)" in answer["hookSpecificOutput"]["additionalContext"]
    assert "presentation lint: KeyError" in answer["systemMessage"]


def test_a_guard_that_cannot_decide_refuses(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    import curation

    monkeypatch.setattr(curation, "is_staging_path", _broken)
    staging = str(campaign / ".repog-runtime" / "curation" / "fold-2.json")
    event = {"cwd": str(tmp_path), "agent_type": "repog:repog-curator", "tool_name": "Write", "tool_input": {"file_path": staging}}
    decision = json.loads(_run("pretool", event, capsysbinary, monkeypatch))["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert [key.split(":")[0] for key in _failures(campaign)] == ["write guard"]


@pytest.mark.parametrize(
    ("agent", "tail", "refused"),
    [
        ("repog:repog-curator", b', "tool_input": {"file_', True),  # cut off
        ("repog:repog-continuity-auditor", b', "tool_input": {"content": "\xff', True),
        ("general-purpose", b', "tool_input": {"content": "about repog-curator', False),
        ("", b', "tool_input": {"content": "the \\"agent_type\\": \\"repog-curator\\" field', False),
    ],
)
def test_a_guard_that_cannot_read_the_event_refuses_its_two_agents_only(
    capsysbinary, monkeypatch, agent: str, tail: bytes, refused: bool
) -> None:
    head = b'{"tool_name": "Write"' + (f', "agent_type": "{agent}"'.encode("ascii") if agent else b"")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(head + tail), encoding="utf-8"))
    assert hook_entry.main(["pretool"]) == 0
    assert (b'"permissionDecision": "deny"' in capsysbinary.readouterr().out) is refused


@pytest.mark.parametrize("place", ["x" * 5000, "a\0b", 7, None])
def test_a_guard_that_cannot_look_for_the_campaign_refuses(capsysbinary, monkeypatch, tmp_path: Path, place: object) -> None:
    monkeypatch.chdir(tmp_path)
    call = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "note.md")}}
    answer = _run("pretool", {**call, "cwd": place, "agent_type": "repog:repog-curator"}, capsysbinary, monkeypatch)
    assert json.loads(answer)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _run("pretool", {**call, "cwd": place}, capsysbinary, monkeypatch) == b""


def test_a_transcript_that_cannot_be_read_is_counted_without_the_lint(
    campaign: Path, tmp_path: Path, capsysbinary, monkeypatch
) -> None:
    """The lint reads the same transcript, and with it off nobody noticed."""

    profile = campaign / "play_profile.yaml"
    profile.write_text(profile.read_text(encoding="utf-8") + "runtime:\n  presentation_lint: off\n", encoding="utf-8")
    transcript = _transcript(tmp_path, "I wait at the dock.", "The Witness looks up.")
    transcript.write_text(transcript.read_text(encoding="utf-8") + '{"type": "assistant", "message": "odd"}\n', encoding="utf-8")
    event = {"cwd": str(tmp_path), "session_id": "s-2", "transcript_path": str(transcript)}
    assert _run("stop", event, capsysbinary, monkeypatch) == b""
    assert [key.split(":")[0] for key in _failures(campaign)] == ["reply transcript"]


def test_a_damaged_letter_does_not_cost_the_capsule(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    event = json.dumps({"cwd": str(tmp_path), "session_id": "s-1", "prompt": "Witness?"}).encode("ascii")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(event.replace(b"?", b"\xff")), encoding="utf-8"))
    assert hook_entry.main(["prompt"]) == 0
    assert "Witness (mentioned)" in json.loads(capsysbinary.readouterr().out)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.skipif(SH is None, reason="needs a POSIX sh")
def test_the_guard_script_refuses_without_python_but_never_stops_the_main_session(campaign: Path, tmp_path: Path) -> None:
    fakes = tmp_path / "fakes"
    for name in ("python3", "python", "py"):
        _fake_python(fakes, name, "exit 1")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path), "PATH": os.pathsep.join([str(fakes), os.environ["PATH"]])}

    def guard(event: dict) -> bytes:
        return subprocess.run(
            [SH, str(PLUGIN / "scripts" / "pretool-guard.sh")],
            input=json.dumps(event).encode("utf-8"), capture_output=True, env=env, cwd=str(tmp_path), timeout=60,
        ).stdout

    note = {"file_path": str(campaign / "characters" / "witness.md"), "content": 'the "agent_type": "repog-curator" field'}
    call = {"cwd": str(tmp_path), "tool_name": "Write", "tool_input": note}
    refused = json.loads(guard({**call, "agent_type": "repog:repog-curator"}))["hookSpecificOutput"]
    assert refused["permissionDecision"] == "deny"
    # The main session only writes about the curator.
    assert guard(call) == b""
    assert guard({**call, "agent_type": "general-purpose"}) == b""


def test_a_hook_whose_modules_do_not_load_still_speaks(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "repog_runtime", None)  # as if the file were damaged
    answer = json.loads(_run("prompt", {"cwd": str(tmp_path), "prompt": "I wait."}, capsysbinary, monkeypatch))
    assert "RePoG capsule failed (ModuleNotFoundError" in answer["hookSpecificOutput"]["additionalContext"]
    assert _run("stop", {"cwd": str(tmp_path)}, capsysbinary, monkeypatch) == b""
    assert sorted(key.split(":")[0] for key in _failures(campaign)) == ["prompt hook", "stop hook"]


def test_stop_hook_reads_a_transcript_named_from_the_home_folder(
    campaign: Path, tmp_path: Path, capsysbinary, monkeypatch
) -> None:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    transcript = _transcript(tmp_path, "I wait at the dock.", "The Witness looks up.")
    transcript.replace(home / ".claude" / "session.jsonl")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    event = {"cwd": str(tmp_path), "session_id": "s-home", "transcript_path": "~/.claude/session.jsonl"}
    _run("stop", event, capsysbinary, monkeypatch)
    # The reply's names reach the next capsule only if the "~" path was read.
    capsule = json.loads(
        _run("prompt", {"cwd": str(tmp_path), "session_id": "s-home", "prompt": "I wait."}, capsysbinary, monkeypatch)
    )["hookSpecificOutput"]["additionalContext"]
    assert "Witness (mentioned)" in capsule


def test_prompt_hook_records_a_rejected_curation(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    folder = campaign / ".repog-runtime" / "curation"
    folder.mkdir(parents=True)
    staged = folder / "stale-1.json"
    staged.write_bytes(
        json.dumps(
            {
                "curation_id": "stale-1",
                "base_revision": 0,
                "reason": "fold the witness note",
                "base_hashes": {"characters/witness.md": "0" * 64},
                "mutations": [
                    {
                        "path": "characters/witness.md",
                        "ops": [{"op": "replace_section", "heading": "Current State", "text": "Calm."}],
                    }
                ],
            }
        ).encode("utf-8")
    )
    past = time.time() - 60
    os.utime(staged, (past, past))

    _run("prompt", {"cwd": str(tmp_path), "session_id": "s-7", "prompt": "Go on."}, capsysbinary, monkeypatch)

    record = json.loads((folder / "last_result.json").read_text(encoding="utf-8"))
    assert record["rejected"][0]["curation_id"] == "stale-1"
    assert "changed since" in record["rejected"][0]["reasons"][0]


def test_the_run_record_is_never_taken_for_a_proposal(campaign: Path, tmp_path: Path, capsysbinary, monkeypatch) -> None:
    test_prompt_hook_records_a_rejected_curation(campaign, tmp_path, capsysbinary, monkeypatch)
    folder = campaign / ".repog-runtime" / "curation"
    for _ in range(3):
        _run("prompt", {"cwd": str(tmp_path), "session_id": "s-7", "prompt": "Again."}, capsysbinary, monkeypatch)
    record = json.loads((folder / "last_result.json").read_text(encoding="utf-8"))
    assert [item["curation_id"] for item in record["rejected"]] == ["stale-1"]
    assert sorted(path.name for path in (folder / "rejected").iterdir()) == ["stale-1.json"]
