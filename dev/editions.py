"""Keep the shared files of the three RePoG editions the same.

A shared file is changed in `claude-plugin/plugin/`. The workspace (the
repository root) and `antigravity-plugin/plugin/` hold copies of it, because
each edition ships on its own.

    python dev/editions.py                  check: one line per file out of step, exit status 1
    python dev/editions.py sync             copy every shared file to the editions that lag
    python dev/editions.py reviewed PATH... the copies of PATH that differ on purpose fit its source again

`editions.json` lists what is not a plain copy: files that differ on purpose,
with the reason and the source version they were last compared with, and files
that only some editions have. A change to a source file therefore reaches
every edition or names the copies that still need a look. `sync` leaves those
alone. It writes over a plain copy only when the text there is one its source
has had: in a commit, or in an earlier `sync`, which notes in `.git` what it
gave each copy. Anything else is somebody's own change and is kept.
Line endings are not compared: each copy keeps its own.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "dev/editions.json"
SOURCE = "claude-plugin/plugin"
COPIES = {"workspace": ".", "antigravity": "antigravity-plugin/plugin"}
NOTED = "repog-editions.json"  # inside .git, so that no commit takes it along
# What Python, desktops, editors, and merges leave in a folder, and what is one machine's own; it belongs to no edition.
LEFTOVERS = (
    "__pycache__", "*.pyc", ".*_cache", ".venv", "venv", ".DS_Store", "._*", "Thumbs.db", ".vscode", ".idea",
    "*~", ".#*", "*.sw[op]", "*.tmp", "*.bak", "*.orig", "*.rej", "*.log", ".env", ".env.*",
)  # fmt: skip


def _place(root: Path, edition: str, path: str) -> Path:
    """Where `path` lives in an edition; a plugin keeps its tests beside the folder it ships."""

    folder = root / edition
    return (folder.parent if path.startswith("tests/") and edition != "." else folder) / path


def _plain(data: bytes) -> bytes:
    return data if b"\0" in data else data.replace(b"\r\n", b"\n")


def digest(data: bytes) -> str:
    return hashlib.sha256(_plain(data)).hexdigest()[:12]


def _with_endings_of(target: bytes | None, source: bytes) -> bytes:
    """`source` with the line endings the copy already uses; a mixed or new copy takes the source's bytes."""

    if target is None or b"\0" in source:
        return source
    crlf = target.count(b"\r\n")
    if crlf and crlf != target.count(b"\n"):
        return source
    return _plain(source).replace(b"\n", b"\r\n") if crlf else _plain(source)


def _files(root: Path, edition: str, shared: list[str]) -> set[str]:
    base = root / edition
    found: set[str] = set()
    for name in shared:
        path = base / name
        paths = [path] if path.is_file() else path.rglob("*") if path.is_dir() else []
        found.update(
            item.relative_to(base).as_posix()
            for item in paths
            if item.is_file() and not _leftover(item.relative_to(base))
        )
    return found


def _leftover(path: Path) -> bool:
    return any(fnmatch(part, pattern) for part in path.parts for pattern in LEFTOVERS)


def _matches(path: str, patterns: dict[str, Any]) -> str | None:
    return next((pattern for pattern in patterns if fnmatch(path, pattern)), None)


def compare(root: Path, manifest: dict[str, Any]) -> Iterator[tuple[str, str, str, str]]:
    """(edition, path, state, detail) for each file out of step; a state of `stale` or `missing` is what `sync` repairs."""

    return (item for item in _walk(root, manifest) if item[2] != "equal")


def _walk(root: Path, manifest: dict[str, Any]) -> Iterator[tuple[str, str, str, str]]:
    sources = _files(root, SOURCE, manifest["shared"])
    for name, edition in COPIES.items():
        rules = manifest[name]
        copies = _files(root, edition, manifest["shared"])
        used: set[str] = set()
        tests = {f"tests/{test}" for test in rules["tests"]}
        for path in sorted(sources | tests):
            source = _place(root, SOURCE, path)
            copy = _place(root, edition, path)
            if not source.is_file():
                yield name, path, "unknown", f"is listed under tests, but {SOURCE.split('/')[0]} has no such file"
                continue
            absent = _matches(path, rules["absent"])
            if absent:
                used.add(absent)
                if copy.is_file():
                    yield name, path, "unexpected", "exists, but is listed as absent"
                continue
            own = _matches(path, rules["own"])
            if own:
                used.add(own)
                yield name, path, "taken", f"is this edition's own, but {SOURCE} has a file of that name too; rename one"
                continue
            entry = rules["differs"].get(path)
            if not copy.is_file():
                if entry is None:
                    yield name, path, "missing", "has no copy"
                else:
                    used.add(path)
                    yield name, path, "gone", "is listed under differs, but is gone; restore it or remove its entry"
                continue
            data, held = source.read_bytes(), copy.read_bytes()
            if entry is not None:
                used.add(path)
                if _plain(data) == _plain(held):
                    yield name, path, "same", "no longer differs; remove its entry from differs"
                elif entry["source"] != digest(data):
                    yield name, path, "unreviewed", (
                        f"its source changed after the last comparison; carry over what applies, then run: "
                        f"python dev/editions.py reviewed {path}"
                    )
            elif _plain(data) != _plain(held):
                yield name, path, "stale", "is not the same as its source"
            else:
                yield name, path, "equal", ""
        namesakes = _tests(root, SOURCE) & _tests(root, edition)
        own_tests = {f"tests/{test}" for test in rules["own_tests"]}
        for path in sorted(namesakes - tests - own_tests):
            yield name, path, "unlisted", "has a namesake in the source; list it under tests if it is a copy, else under own_tests"
        for path in sorted(own_tests - namesakes):
            yield name, path, "unused", "is listed under own_tests, but only one side has it now"
        for path in sorted(copies - sources):
            own = _matches(path, rules["own"])
            if own:
                used.add(own)
            else:
                yield name, path, "unlisted", "exists only here; list it under own with the reason"
        listed = {**rules["absent"], **rules["own"], **rules["differs"]}
        for entry in sorted(set(listed) - used):
            yield name, entry, "unused", "is listed, but no file matches it"


def _tests(root: Path, edition: str) -> set[str]:
    return {f"tests/{path.name}" for path in _place(root, edition, "tests/test_.py").parent.glob("test_*.py")}


def _git(root: Path, *command: str, given: str = "") -> bytes:
    """What git answers; nothing without git, a repository, or a commit."""

    call = ["git", "-C", str(root), *command]
    try:
        return subprocess.run(call, input=given.encode("utf-8"), capture_output=True, check=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return b""


def _committed(root: Path, paths: set[str]) -> set[bytes]:
    """The ids of every version the history holds of these files."""

    if not paths:
        return set()  # without a path, git would list everything
    # On standard input, because a command line on Windows is too short for every path.
    listed = _git(root, "rev-list", "--objects", "--full-history", "--stdin", given="\n".join(["HEAD", "--", *sorted(paths), ""]))
    return {line.split(b" ")[0] for line in listed.splitlines()}


def _blobs(data: bytes) -> set[bytes]:
    """The ids git gives this text, saved with either line ending."""

    texts = {data, _plain(data), _plain(data).replace(b"\n", b"\r\n")}
    return {hashlib.sha1(b"blob %d\0%s" % (len(text), text)).hexdigest().encode("ascii") for text in texts}


def sync(root: Path, manifest: dict[str, Any]) -> Iterator[str]:
    """Write the copies that lag, one line for each, and note what each copy was given."""

    noted = _git(root, "rev-parse", "--git-path", NOTED).decode("utf-8", errors="replace").strip()
    note = root / noted if noted else None
    try:
        given = json.loads(note.read_text(encoding="utf-8")) if note else {}
    except (OSError, ValueError):
        given = {}
    items = [(name, path, state) for name, path, state, _ in _walk(root, manifest) if state in {"equal", "stale", "missing"}]
    committed = _committed(root, {_place(root, SOURCE, path).relative_to(root).as_posix() for _, path, state in items if state == "stale"})
    for name, path, state in items:
        source, copy = _place(root, SOURCE, path), _place(root, COPIES[name], path)
        origin, target = (item.relative_to(root).as_posix() for item in (source, copy))
        data = source.read_bytes()
        if state != "equal":
            held = copy.read_bytes() if state == "stale" else None
            if held is not None and given.get(target) != digest(held) and not committed & _blobs(held):
                yield (
                    f"kept     {target} holds a change that {origin} never had; "
                    "carry over what should stay, delete the copy, and sync again"
                )
                continue
            # A copy that is gone comes back with the line endings a checkout gives it.
            endings = held or _git(root, "cat-file", "--filters", f"HEAD:{target}") or None
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(_with_endings_of(endings, data))
            yield f"copied   {target}"
        given[target] = digest(data)
    if note:
        note.write_text(json.dumps(given, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def reviewed(root: Path, manifest: dict[str, Any], paths: list[str]) -> list[str]:
    marked = []
    for path in paths:
        source = _place(root, SOURCE, path)
        entries = [(name, manifest[name]["differs"][path]) for name in COPIES if path in manifest[name]["differs"]]
        if not entries or not source.is_file():
            raise SystemExit(f"{path} is not listed under differs for any edition")
        for name, entry in entries:
            entry["source"] = digest(source.read_bytes())
            marked.append(f"{name}: {path}")
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    (root / MANIFEST).write_text(text, encoding="utf-8", newline="\n")
    return marked


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=("check", "sync", "reviewed"), default="check")
    parser.add_argument("paths", nargs="*", help="for `reviewed`: paths as editions.json lists them")
    args = parser.parse_args(argv)
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if args.command == "sync":
        for line in sync(root, manifest):
            print(line)
    elif args.command == "reviewed":
        for line in reviewed(root, manifest, args.paths):
            print(f"reviewed {line}")
    problems = list(compare(root, manifest))
    for name, path, _, detail in problems:
        print(f"{name}: {path} {detail}")
    if not problems:
        print("The editions are in step.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
