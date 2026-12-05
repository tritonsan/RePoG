from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest


PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


@pytest.fixture(autouse=True)
def _no_project_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)


# The hooks themselves are Antigravity's now (test_antigravity_hook.py); these
# are the runtime helpers they and the capsule share.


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

