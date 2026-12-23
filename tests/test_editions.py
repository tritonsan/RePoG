"""The three editions share one core: `dev/editions.py` and its list of intentional differences."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dev"))

import editions  # noqa: E402


def test_the_editions_are_in_step() -> None:
    manifest = json.loads((ROOT / editions.MANIFEST).read_text(encoding="utf-8"))
    problems = [f"{name}: {path} {detail}" for name, path, _, detail in editions.compare(ROOT, manifest)]
    assert not problems, "run `python dev/editions.py` and follow it:\n" + "\n".join(problems)


def test_every_difference_has_a_reason() -> None:
    manifest = json.loads((ROOT / editions.MANIFEST).read_text(encoding="utf-8"))
    for name in editions.COPIES:
        rules = manifest[name]
        reasons = {**rules["absent"], **rules["own"], **{path: entry["why"] for path, entry in rules["differs"].items()}}
        assert all(isinstance(why, str) and why.strip() for why in reasons.values()), name


@pytest.mark.parametrize("folder", [editions.SOURCE, *editions.COPIES.values()])
def test_every_rule_text_a_workflow_names_exists_in_its_edition(folder: str) -> None:
    """A playbook that was split, renamed, or left out would otherwise be missed only when play needs it."""

    root = ROOT / folder
    texts = {path.relative_to(root).as_posix() for top in ("workflows", "briefs", "docs") for path in (root / top).rglob("*.md")}
    unknown = set()
    for text in sorted(texts):
        for named in re.findall(r"`((?:\.\./|workflows/|playbooks/|briefs/|docs/|deep_v8/)[\w./-]+\.md)`", (root / text).read_text(encoding="utf-8")):
            path = re.sub(r"^(?:\.\./)+", "", named)
            if not any(known == path or known.endswith("/" + path) for known in texts):
                unknown.add(f"{text}: {named}")
    assert not unknown


MANIFEST = {
    "shared": ["tools", "NOTE.md"],
    "workspace": {
        "tests": ["test_a.py"],
        "own_tests": ["test_host.py"],
        "absent": {"tools/hook.py": "no hooks"},
        "own": {"tools/pack.py": "builds"},
        "differs": {},
    },
    "antigravity": {
        "tests": [],
        "own_tests": [],
        "absent": {"tools/hook.py": "no hooks"},
        "own": {},
        "differs": {"NOTE.md": {"why": "host", "source": ""}},
    },
}
CORE, COPY = "claude-plugin/plugin/tools/core.py", "tools/core.py"


def _git(root: Path, *command: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false")
    subprocess.run(["git", "-C", str(root), *identity, *command], check=True, capture_output=True)


def _commit(root: Path) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "a change")


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, dict]:
    """A small repository in step: one shared helper, a note that differs on purpose, a hook only the source has."""

    if shutil.which("git") is None:
        pytest.skip("needs git")

    def write(path: str, data: bytes) -> None:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(data)

    plugin, other = "claude-plugin/plugin", "antigravity-plugin/plugin"
    write(f"{plugin}/tools/core.py", b"one\ntwo\n")
    write("tools/core.py", b"one\r\ntwo\r\n")
    write(f"{other}/tools/core.py", b"one\ntwo\n")
    write(f"{plugin}/NOTE.md", b"for all\n")
    write("NOTE.md", b"for all\n")
    write(f"{other}/NOTE.md", b"for this host\n")
    write(f"{plugin}/tools/hook.py", b"hook\n")
    write("tools/pack.py", b"pack\n")
    write("tools/__pycache__/core.pyc", b"\0")
    write("claude-plugin/tests/test_a.py", b"test\n")
    write("tests/test_a.py", b"test\n")
    write("tests/test_own.py", b"the workspace's own test\n")
    write("claude-plugin/tests/test_host.py", b"hooks\n")
    write("tests/test_host.py", b"no hooks\n")
    manifest = copy.deepcopy(MANIFEST)
    manifest["antigravity"]["differs"]["NOTE.md"]["source"] = editions.digest(b"for all\n")
    write(editions.MANIFEST, json.dumps(manifest).encode("utf-8"))
    _git(tmp_path, "init", "-q")
    _commit(tmp_path)
    return tmp_path, manifest


def _states(root: Path, manifest: dict) -> list[tuple[str, str, str]]:
    return [(name, path, state) for name, path, state, _ in editions.compare(root, manifest)]


def test_a_changed_source_reaches_every_copy_in_its_own_line_endings(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    assert _states(root, manifest) == []
    (root / "claude-plugin/plugin/tools/core.py").write_bytes(b"one\nthree\n")
    (root / "claude-plugin/plugin/tools/new.py").write_bytes(b"new\n")
    (root / "claude-plugin/tests/test_a.py").write_bytes(b"test more\n")
    assert _states(root, manifest) == [
        ("workspace", "tests/test_a.py", "stale"),
        ("workspace", "tools/core.py", "stale"),
        ("workspace", "tools/new.py", "missing"),
        ("antigravity", "tools/core.py", "stale"),
        ("antigravity", "tools/new.py", "missing"),
    ]
    assert editions.main(["check"], root=root) == 1 and editions.main(["sync"], root=root) == 0
    assert (root / "tools/core.py").read_bytes() == b"one\r\nthree\r\n"
    assert (root / "antigravity-plugin/plugin/tools/core.py").read_bytes() == b"one\nthree\n"
    assert (root / "tests/test_a.py").read_bytes() == b"test more\n"


def test_a_copy_that_differs_on_purpose_is_looked_at_when_its_source_changes(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    (root / "claude-plugin/plugin/NOTE.md").write_bytes(b"for all, and more\n")
    assert editions.main(["sync"], root=root) == 1  # the plain copy is written, the other is only named
    assert (root / "NOTE.md").read_bytes() == b"for all, and more\n"
    assert (root / "antigravity-plugin/plugin/NOTE.md").read_bytes() == b"for this host\n"
    assert _states(root, manifest) == [("antigravity", "NOTE.md", "unreviewed")]
    assert editions.main(["reviewed", "NOTE.md"], root=root) == 0
    with pytest.raises(SystemExit, match="not listed under differs"):
        editions.main(["reviewed", "tools/core.py"], root=root)


def test_sync_writes_nothing_over_a_file_an_edition_has_for_itself(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    (root / "claude-plugin/plugin/tools/pack.py").write_bytes(b"another helper of the same name\n")
    assert editions.main(["sync"], root=root) == 1
    assert (root / "tools/pack.py").read_bytes() == b"pack\n"
    assert _states(root, manifest) == [("workspace", "tools/pack.py", "taken")]


def test_a_lost_copy_that_differs_on_purpose_is_not_replaced_by_its_source(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    (root / "antigravity-plugin/plugin/NOTE.md").unlink()
    assert editions.main(["sync"], root=root) == 1
    assert _states(root, manifest) == [("antigravity", "NOTE.md", "gone")]


def test_what_editors_and_merges_leave_behind_belongs_to_no_edition(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    left = [".DS_Store", "._core.py", ".#core.py", "core.py~", "core.py.orig", ".core.py.swp", ".pytest_cache/x", "__pycache__/y"]
    left += [".env", ".env.local", ".vscode/settings.json", "run.log"]
    for folder in ("claude-plugin/plugin/tools", "tools"):
        for name in left:
            (root / folder / name).parent.mkdir(exist_ok=True)
            (root / folder / name).write_bytes(b"left\n")
    assert _states(root, manifest) == []
    (root / "claude-plugin/plugin/tools/.gitkeep").write_bytes(b"")  # a hidden file someone wants
    assert [state for _, _, state in _states(root, manifest)] == ["missing", "missing"]


def _in_the_copy_only(root: Path) -> None:
    (root / COPY).write_bytes(b"one\r\nmine\r\n")


def _committed_in_the_copy_only(root: Path) -> None:
    _in_the_copy_only(root)
    _commit(root)


def _on_both_sides(root: Path) -> None:
    _in_the_copy_only(root)
    (root / CORE).write_bytes(b"one\nyours\n")


def _after_a_sync(root: Path) -> None:
    (root / CORE).write_bytes(b"one\nyours\n")
    assert editions.main(["sync"], root=root) == 0
    _in_the_copy_only(root)


def _without_a_commit(root: Path) -> None:
    shutil.rmtree(root / ".git", onerror=lambda remove, path, _: (Path(path).chmod(0o700), remove(path)))
    _git(root, "init", "-q")
    _in_the_copy_only(root)


@pytest.mark.parametrize(
    "change", [_in_the_copy_only, _committed_in_the_copy_only, _on_both_sides, _after_a_sync, _without_a_commit]
)
def test_a_change_made_in_a_copy_is_kept_until_its_source_has_it(
    repo: tuple[Path, dict], change, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whoever edits the workspace's copy and then runs `sync` would lose that work."""

    root, _ = repo
    change(root)
    assert editions.main(["sync"], root=root) == 1
    assert (root / COPY).read_bytes() == b"one\r\nmine\r\n"
    assert f"{COPY} holds a change that {CORE} never had" in capsys.readouterr().out
    (root / CORE).write_bytes(b"one\nmine\n")  # carried over
    assert editions.main(["sync"], root=root) == 0
    (root / CORE).write_bytes(b"one\nmine, better\n")
    assert editions.main(["sync"], root=root) == 0
    assert (root / COPY).read_bytes() == b"one\r\nmine, better\r\n"


def test_without_git_nothing_is_written_over(repo: tuple[Path, dict], monkeypatch: pytest.MonkeyPatch) -> None:
    root, _ = repo
    (root / CORE).write_bytes(b"one\nthree\n")
    (root / "claude-plugin/plugin/tools/new.py").write_bytes(b"new\n")
    monkeypatch.setenv("PATH", "")
    assert editions.main(["sync"], root=root) == 1
    assert (root / COPY).read_bytes() == b"one\r\ntwo\r\n" and (root / "tools/new.py").read_bytes() == b"new\n"


def test_a_source_changed_time_and_again_reaches_its_copies_each_time(repo: tuple[Path, dict]) -> None:
    root, _ = repo
    new = "claude-plugin/plugin/tools/new.py"
    for text in (b"first\n", b"second\n", b"third\n"):  # nothing committed in between
        (root / CORE).write_bytes(text)
        (root / new).write_bytes(text)
        assert editions.main(["sync"], root=root) == 0
    assert (root / COPY).read_bytes() == b"third\r\n" and (root / "tools/new.py").read_bytes() == b"third\n"
    _commit(root)
    for text in (b"fourth\n", b"fifth\n"):  # committed, but not synced, as a first pull request may come
        (root / CORE).write_bytes(text)
        _commit(root)
    (root / ".git" / editions.NOTED).unlink()  # another computer
    assert editions.main(["sync"], root=root) == 0
    assert (root / COPY).read_bytes() == b"fifth\r\n"
    (root / COPY).unlink()  # what `sync` advises for a copy it kept
    assert editions.main(["sync"], root=root) == 0
    assert (root / COPY).read_bytes() == b"fifth\r\n"


def test_a_test_with_a_namesake_in_the_source_is_a_copy_or_named(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    (root / "claude-plugin/tests/test_own.py").write_bytes(b"another\n")
    (root / "tests/test_host.py").unlink()
    assert _states(root, manifest) == [("workspace", "tests/test_own.py", "unlisted"), ("workspace", "tests/test_host.py", "unused")]


def test_the_list_names_real_files_only(repo: tuple[Path, dict]) -> None:
    root, manifest = repo
    (root / "tools/stray.py").write_bytes(b"stray\n")
    (root / "tools/hook.py").write_bytes(b"hook\n")
    (root / "tools/pack.py").unlink()
    (root / "antigravity-plugin/plugin/NOTE.md").write_bytes(b"for all\r\n")
    manifest["workspace"]["tests"].append("test_gone.py")
    assert _states(root, manifest) == [
        ("workspace", "tests/test_gone.py", "unknown"),
        ("workspace", "tools/hook.py", "unexpected"),
        ("workspace", "tools/stray.py", "unlisted"),
        ("workspace", "tools/pack.py", "unused"),
        ("antigravity", "NOTE.md", "same"),
    ]
