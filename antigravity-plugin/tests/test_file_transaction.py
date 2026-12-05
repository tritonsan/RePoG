"""A file transaction treats every spelling of one file as one target."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import file_transaction as tx


class _Interrupted(BaseException):
    """Stops a batch mid-apply, before its rollback, as a killed process would."""


def interrupt_batch(root: Path) -> Path:
    """The prepared journal a batch of a.md and b.md leaves after only a.md was applied."""

    (root / "a.md").write_bytes(b"before a")
    (root / "b.md").write_bytes(b"before b")

    def interrupt(path: Path, payload: bytes | None) -> None:
        tx.atomic_bytes(path, payload)
        raise _Interrupted

    with tx.campaign_lock(root), pytest.raises(_Interrupted):
        tx.commit_files(root, {"a.md": b"after a", "b.md": b"after b"}, apply_file=interrupt)
    return next((root / tx.TRANSACTION_DIR / tx.JOURNAL_DIR).iterdir())


@pytest.mark.parametrize(
    ("first", "second"),
    [("note.md", "Note.md"), ("été.md", "été.md")],
    ids=["case", "normalization"],
)
def test_two_spellings_of_one_file_are_one_target(tmp_path: Path, first: str, second: str) -> None:
    # os.path.normcase folds case only on Windows; macOS opens both spellings
    # as one file too, so the batch would write it twice and lose a payload.
    (tmp_path / first).write_bytes(b"before")
    with tx.campaign_lock(tmp_path), pytest.raises(tx.FileTransactionError, match="unique") as caught:
        tx.commit_files(tmp_path, {first: b"first", second: b"second"})
    assert caught.value.category == "input_invalid"
    assert (tmp_path / first).read_bytes() == b"before"


def test_a_journal_naming_one_target_in_two_spellings_is_refused(tmp_path: Path) -> None:
    journal = interrupt_batch(tmp_path)
    manifest_path = journal / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["targets"][1]["path"] = "A.md"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with tx.campaign_lock(tmp_path), pytest.raises(tx.FileTransactionError, match="duplicate transaction target"):
        tx.recover(tmp_path)
    assert (tmp_path / "a.md").read_bytes() == b"after a"
