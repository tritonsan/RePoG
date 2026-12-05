"""The Antigravity package: manifest, logo, hooks file, skills, and content policy.

The Antigravity marketplace reviews a plugin by hand after `agy plugin
validate --strict` passes with no findings. These tests hold the listed
manifest rules locally, check that no Claude Code-only file ships, pin the
content policy this edition states, and run the validator itself when `agy`
is installed.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any

import pytest

import antigravity_hook

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
MANIFEST = PLUGIN / "plugin.json"
CONTENT = PLUGIN / "workflows" / "worldbuild" / "playbooks" / "content_boundaries.md"
BOUNDARIES = PLUGIN / "templates" / "campaign" / "boundaries.md"
README = PLUGIN / "README.md"
SKILL_LIMIT = 24_000  # bytes, Antigravity's limit for one SKILL.md
LOGO_TYPES = {".png", ".svg", ".jpg", ".jpeg", ".webp"}


def _manifest() -> dict[str, Any]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _flat(text: str) -> str:
    return " ".join(text.split())


def _quotes(text: str) -> list[str]:
    """Each Markdown block quote of `text`, flattened to one line."""

    blocks = re.findall(r"(?m)((?:^>.*\n?)+)", text.replace("\r\n", "\n"))
    return [_flat(" ".join(line.lstrip(">").strip() for line in block.splitlines())) for block in blocks]


def _shipped_markdown() -> list[Path]:
    # docs/ holds design notes shared with the Claude Code edition; the GM
    # never routes to them.
    return [path for path in sorted(PLUGIN.rglob("*.md")) if "docs" not in path.relative_to(PLUGIN).parts]


# ---------------------------------------------------------------------------
# Manifest and logo
# ---------------------------------------------------------------------------


def test_manifest_meets_the_marketplace_rules() -> None:
    manifest = _manifest()
    assert manifest["$schema"] == "https://antigravity.google/schemas/v1/plugin.json"
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", manifest["name"])
    display = manifest["displayName"]
    assert display.strip() == display and display
    for prefix in ("antigravity", "gemini", "claude", "cursor"):
        assert not display.casefold().startswith(prefix)
    for suffix in ("plugin", "mcp"):
        assert not display.casefold().endswith(suffix)
    description = manifest["description"]
    assert 120 <= len(description) <= 160
    assert 1 <= len(re.findall(r"[.!?](?:\s|$)", description)) <= 2
    assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", manifest["version"])
    author = manifest["author"]
    assert author["name"] and author["url"].startswith("https://")
    for key in ("homepage", "repository"):
        assert manifest[key].startswith("https://")
    assert manifest["license"] == "Apache-2.0" and (PLUGIN / "LICENSE").is_file()
    assert manifest["keywords"] and all(re.fullmatch(r"[a-z0-9-]+", word) for word in manifest["keywords"])
    prompts = manifest["suggestedPrompts"]
    assert 1 <= len(prompts) <= 3
    assert all(isinstance(prompt, str) and prompt.strip() and len(prompt) <= 80 for prompt in prompts)
    assert (PLUGIN / "README.md").is_file()


def test_logo_is_a_local_square_image_with_padding() -> None:
    relative = _manifest()["logo"]
    assert not re.match(r"[a-z]+://", relative) and not Path(relative).is_absolute()
    logo = (PLUGIN / relative).resolve()
    assert logo.is_file() and PLUGIN.resolve() in logo.parents
    assert logo.suffix.casefold() in LOGO_TYPES
    raw = logo.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR"
    width, height = struct.unpack(">II", raw[16:24])
    assert width == height >= 128
    image_module = pytest.importorskip("PIL.Image")
    with image_module.open(logo) as image:
        alpha = image.convert("RGBA").getchannel("A")
        left, top, right, bottom = alpha.getbbox()
        margin = width * 0.08  # about 10% transparent padding on every side
        assert left >= margin and top >= margin
        assert width - right >= margin and height - bottom >= margin
        assert alpha.getpixel((0, 0)) == 0 and alpha.getpixel((width - 1, height - 1)) == 0


# ---------------------------------------------------------------------------
# Hooks, skills, and what ships
# ---------------------------------------------------------------------------


def test_hooks_file_calls_the_adapter_for_two_events() -> None:
    hooks = json.loads((PLUGIN / "hooks.json").read_text(encoding="utf-8"))
    assert list(hooks) == ["repog"]
    events = hooks["repog"]
    assert set(events) == {"SessionStart", "PreInvocation"}
    expected = {"SessionStart": "session-start", "PreInvocation": "pre-invocation"}
    for event, entries in events.items():
        assert len(entries) == 1
        entry = entries[0]
        assert entry["type"] == "command" and 0 < entry["timeout"] <= 30
        assert entry["command"] == f"python -X utf8 -B tools/antigravity_hook.py {expected[event]}"
        assert expected[event] in antigravity_hook.HANDLERS
    assert (PLUGIN / "tools" / "antigravity_hook.py").is_file()


def test_no_claude_code_only_file_ships() -> None:
    for relative in (
        ".claude-plugin",
        "AGENTS.md",
        "CLAUDE.md",
        "agents",
        "output-styles",
        "scripts",
        "hooks/hooks.json",
        "tools/hook_entry.py",
    ):
        assert not (PLUGIN / relative).exists(), relative


@pytest.mark.parametrize("skill", sorted(path.parent.name for path in PLUGIN.glob("skills/*/SKILL.md")))
def test_each_skill_fits_and_names_its_folder(skill: str) -> None:
    raw = (PLUGIN / "skills" / skill / "SKILL.md").read_bytes()
    assert len(raw) < SKILL_LIMIT
    match = re.match(rb"---\n(.*?)\n---\n", raw, re.S)
    assert match, "a skill needs YAML frontmatter"
    fields = dict(line.split(": ", 1) for line in match.group(1).decode("utf-8").splitlines())
    assert fields["name"] == skill
    assert 40 <= len(fields["description"]) <= 1024


def test_both_skills_ship() -> None:
    assert sorted(path.parent.name for path in PLUGIN.glob("skills/*/SKILL.md")) == ["new", "play"]


def test_no_shipped_text_names_the_claude_code_launcher() -> None:
    for path in [*_shipped_markdown(), *sorted((PLUGIN / "tools").glob("*.py"))]:
        text = path.read_text(encoding="utf-8")
        for phrase in ("repog.sh", "CLAUDE_PLUGIN_ROOT", "hook_entry"):
            assert phrase not in text, (path.relative_to(PLUGIN).as_posix(), phrase)


def test_the_workspace_rule_is_written_once_and_never_overwritten(tmp_path: Path) -> None:
    import plugin_campaign

    result = plugin_campaign.init_campaign(tmp_path)
    assert result["created"] == ["campaign/", ".agents/rules/repog.md"]
    rule = (tmp_path / ".agents" / "rules" / "repog.md").read_text(encoding="utf-8")
    assert rule.startswith("---\ntrigger: always_on\n---\n")
    assert "RePoG `play` skill" in rule
    assert not (tmp_path / ".claude").exists() and not (tmp_path / "CLAUDE.md").exists()

    other = tmp_path / "other"
    other.mkdir()
    own = other / ".agents" / "rules" / "repog.md"
    own.parent.mkdir(parents=True)
    own.write_text("my rule\n", encoding="utf-8")
    assert plugin_campaign.init_campaign(other)["skipped"] == [".agents/rules/repog.md"]
    assert own.read_text(encoding="utf-8") == "my rule\n"


# ---------------------------------------------------------------------------
# Content policy: limits only for minors; the model's own policies still apply
# ---------------------------------------------------------------------------


RETIRED = (
    "Anthropic",
    "Usage Policy",
    "Kullanım Politikası",
    "suspension",
    "askıya",
    "no explicit description",
    "never explicit",
    "Limits the GM stated",
    "/rewind",
)


def test_no_shipped_text_keeps_the_retired_content_wording() -> None:
    for path in _shipped_markdown():
        flat = _flat(path.read_text(encoding="utf-8"))
        for phrase in RETIRED:
            assert phrase.casefold() not in flat.casefold(), (path.relative_to(PLUGIN).as_posix(), phrase)


def test_session_zero_offers_open_rows_and_keeps_the_fixed_ones() -> None:
    text = CONTENT.read_text(encoding="utf-8").replace("\r\n", "\n")
    for row in (
        "| Anyone under 18 in a sexual or romantic context, including backstory | fixed: never |",
        "| Graphic violence against children on the page | fixed: never |",
        "| Sexual content | avoid / fade before it starts / implied / open |",
        "| Harm to children | mentioned or offscreen / avoid |",
        "| Non-consensual acts | open / fade / avoid |",
    ):
        assert row in text, row
    flat = _flat(text)
    assert "The GM adds no limits of its own" in flat
    assert "`Model policy statement made: yes`" in flat
    assert (
        "These settings are now this story's limits. Everything they allow remains subject to the content and "
        "safety policies of the model running this session."
    ) in flat
    assert (
        "Bu ayarlar artık bu hikâyenin sınırları. İzin verdikleri her şey, bu oturumu çalıştıran modelin içerik "
        "ve güvenlik politikalarına bağlı kalır."
    ) in flat


def test_the_template_records_the_rows_and_the_statement() -> None:
    text = BOUNDARIES.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "| Anyone under 18 in a sexual or romantic context, including backstory | never (fixed) |" in text
    assert "| Graphic violence against children on the page | never (fixed) | |" in text
    assert "| Sexual content | avoid / fade before it starts / implied / open | |" in text
    assert "| Non-consensual acts | open / fade / avoid | |" in text
    assert "- Model policy statement made: no" in text


def test_the_readme_quotes_the_session_zero_notices_word_for_word() -> None:
    notices = _quotes(CONTENT.read_text(encoding="utf-8"))
    assert len(notices) == 2
    turkish, english = notices
    assert turkish.startswith("**Oynamadan önce.**") and english.startswith("**Before you play.**")
    readme = _quotes(README.read_text(encoding="utf-8"))
    assert english in readme and turkish in readme
    for notice in (english, turkish):
        assert "18" in notice


def test_the_play_skill_states_the_same_policy() -> None:
    flat = _flat((PLUGIN / "skills" / "play" / "SKILL.md").read_text(encoding="utf-8"))
    assert "RePoG sets only the limits that protect minors" in flat
    assert "the GM adds no limits of its own" in flat
    assert "stays subject to the content and safety policies of the model running this session" in flat


# ---------------------------------------------------------------------------
# The marketplace validator itself
# ---------------------------------------------------------------------------


def _agy() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    home = Path.home() / ".gemini" / "bin"
    for name in ("agy.exe", "agy"):
        if (home / name).is_file():
            return str(home / name)
    return None


@pytest.mark.skipif(_agy() is None, reason="needs the Antigravity CLI (agy)")
def test_agy_strict_validation_has_no_findings() -> None:
    completed = subprocess.run(
        [str(_agy()), "plugin", "validate", str(PLUGIN), "--strict", "--json"],
        capture_output=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    report = json.loads(completed.stdout.decode("utf-8"))
    assert report["findings"] == []
    assert report["name"] == "repog"
    assert report["components"]["skills"] == 2 and report["components"]["hooks"] == 1
