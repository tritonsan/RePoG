"""What the writer stores, every helper reads back; what a careful hand writes, every helper reads the same way."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

import check_state
import companion_state
import compile_map_atlas
import odds
import owner_ops
import plain_yaml
import presentation_lint
import repog_runtime
import rpg_state
import scene_capsule
import session_zero_state
import snapshot


TOOLS = Path(plain_yaml.__file__).resolve().parent
AWKWARD = [
    "Room #4",
    "Cell # 12, lower deck",
    'Orla "Ash" Varn',
    "Orla's room",
    "'quoted'",
    '"',
    "C:\\Games\\new",
    "[draft], {almost}",
    "# hash first",
    "key: value - and more",
    "yes",
    "42",
    "Kapı önü, İkinci kat → çatı",
    "one\u2028two\x85three",
]


def _stored(campaign: Path, key: str, value) -> str:
    """The campaign's state text after the writer's own typed edit, also saved to the file."""

    path = campaign / "current_state.yaml"
    op = {"op": "list_set", "key": key, "items": value} if isinstance(value, list) else {"op": "set", "values": {key: value}}
    text = owner_ops.apply_yaml_ops(path.read_text(encoding="utf-8"), [op], label="mutations[0]")
    path.write_text(text, encoding="utf-8")
    return text


SCALAR_READERS: dict[str, Callable[[Path, str], str]] = {
    "capsule": lambda campaign, text: repog_runtime.state_summary(campaign)["location"],
    "writer": lambda campaign, text: rpg_state._nested_scalar(text, "current_scene", "location"),
    "check": lambda campaign, text: check_state._clean_scalar(
        check_state._nested_values(check_state._block(text, "current_scene"))["location"]
    ),
    "map": lambda campaign, text: compile_map_atlas._state_context(campaign)[1],
    "session zero": lambda campaign, text: session_zero_state._block_scalar(text, "current_scene", "location"),
    "companion": lambda campaign, text: companion_state._yaml_scalar(campaign / "current_state.yaml", "location"),
}
LIST_READERS: dict[str, Callable[[Path, str], list[str]]] = {
    "capsule": lambda campaign, text: repog_runtime.state_summary(campaign)["present_npcs"],
    "writer": lambda campaign, text: owner_ops._read_list(
        text.splitlines(), owner_ops._locate_key(text.splitlines(), "current_scene.present_npcs"), "current_scene.present_npcs"
    ),
    "check": lambda campaign, text: check_state._parse_nested_block_list(text, "current_scene", "present_npcs"),
    "check, by indent": lambda campaign, text: check_state._list_at_indent(
        check_state._block(text, "current_scene"), "present_npcs", indent=2
    ),
    "lint": lambda campaign, text: presentation_lint._yaml_list(text, "present_npcs"),
}


@pytest.mark.parametrize("value", AWKWARD)
def test_every_reader_returns_the_scalar_the_writer_stored(campaign: Path, value: str) -> None:
    text = _stored(campaign, "current_scene.location", value)
    assert {name: read(campaign, text) for name, read in SCALAR_READERS.items()} == {name: value for name in SCALAR_READERS}


def test_every_reader_returns_the_list_the_writer_stored(campaign: Path) -> None:
    text = _stored(campaign, "current_scene.present_npcs", AWKWARD)
    assert {name: read(campaign, text) for name, read in LIST_READERS.items()} == {name: AWKWARD for name in LIST_READERS}


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ('  present_npcs: ["Unit #7", "Varn, the elder"]  # tonight', ["Unit #7", "Varn, the elder"]),
        ("  present_npcs: [Unit #7, Orla's brother]", ["Unit #7", "Orla's brother"]),
        ("  present_npcs:\n    - Unit #7 # the newest\n    - 'Orla''s brother'", ["Unit #7", "Orla's brother"]),
        ("  present_npcs:\n    - #7 of the watch\n    - unit #7", ["#7 of the watch", "unit #7"]),
        ("  present_npcs: [#7 of the watch, unit #7]", ["#7 of the watch", "unit #7"]),
        ('  present_npcs: ["Unit #7"] #2 people', ["Unit #7"]),
        ('  present_npcs:\n    - "Unit #7" #1 of 3', ["Unit #7"]),
    ],
)
def test_a_hand_written_list_reads_the_same_everywhere_and_the_writer_accepts_it(
    campaign: Path, line: str, names: list[str]
) -> None:
    path = campaign / "current_state.yaml"
    text = path.read_text(encoding="utf-8").replace("  present_npcs: []", line)
    path.write_text(text, encoding="utf-8")
    assert {name: read(campaign, text) for name, read in LIST_READERS.items()} == {name: names for name in LIST_READERS}
    edited = owner_ops.apply_yaml_ops(
        text, [{"op": "list_add", "key": "current_scene.present_npcs", "items": ["Mira"]}], label="mutations[0]"
    )
    assert check_state._parse_nested_block_list(edited, "current_scene", "present_npcs") == [*names, "Mira"]


LIST_FORMS = {
    "items at the key's own depth": "  present_npcs:\n  - Witness\n  - Mara",
    "items far to the right": "  present_npcs:\n\n        - Witness\n\n        - Mara",
    "a remark beside the key": "  present_npcs:  # tonight\n    - Witness\n    - Mara",
    "a numbered remark beside the key": "  present_npcs: #2 tonight\n    - Witness\n    - Mara",
    "comments over the items": "  present_npcs:\n    # the crew\n    - Witness\n    # a guest\n    - Mara",
    "a comment at the key's own depth": "  present_npcs:\n    - Witness\n  # a guest\n    - Mara",
    "a comment at the margin": "  present_npcs:\n    - Witness\n# a guest\n    - Mara",
    "a comment at the margin before the key": "# people\n  present_npcs:\n    - Witness\n    - Mara",
    "inline with a numbered remark": "  present_npcs: [Witness, Mara]  #2 tonight",
}


def _with_list(campaign: Path, form: str) -> str:
    path = campaign / "current_state.yaml"
    text = path.read_text(encoding="utf-8")
    for old, new in (("  present_npcs: []", form), ("current_scene:\n", "current_scene:  # tonight's scene\n")):
        assert text.count(old) == 1
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")
    return text


def _present(campaign: Path, text: str) -> dict[str, list[str]]:
    (campaign / "current_state.yaml").write_text(text, encoding="utf-8")
    return {name: read(campaign, text) for name, read in LIST_READERS.items()}


@pytest.mark.parametrize("form", LIST_FORMS.values(), ids=LIST_FORMS)
def test_no_remark_or_depth_shortens_a_list(campaign: Path, form: str) -> None:
    text = _with_list(campaign, form)
    assert _present(campaign, text) == {name: ["Witness", "Mara"] for name in LIST_READERS}
    assert {name: read(campaign, text) for name, read in SCALAR_READERS.items()} == {name: "old_dock" for name in SCALAR_READERS}
    findings: list[dict] = []
    check_state._check_current_state_candidate(campaign, text, campaign / "current_state.yaml", findings)
    assert findings == []


@pytest.mark.parametrize("form", LIST_FORMS.values(), ids=LIST_FORMS)
@pytest.mark.parametrize(
    ("op", "names"),
    [
        ({"op": "list_add", "items": ["Orla"]}, ["Witness", "Mara", "Orla"]),
        ({"op": "list_remove", "items": ["Witness"]}, ["Mara"]),
        ({"op": "list_remove", "items": ["Mara"]}, ["Witness"]),
        ({"op": "list_set", "items": ["Mara", "Orla", "Witness"]}, ["Mara", "Orla", "Witness"]),
        ({"op": "list_set", "items": []}, []),
    ],
)
def test_a_typed_edit_of_any_written_form_leaves_one_whole_list(campaign: Path, form: str, op: dict, names: list[str]) -> None:
    text = _with_list(campaign, form)
    edited = owner_ops.apply_yaml_ops(text, [{"key": "current_scene.present_npcs", **op}], label="mutations[0]")
    assert _present(campaign, edited) == {name: names for name in LIST_READERS}
    rest = "  immediate_pressure:"
    assert edited.partition(rest)[2] == text.partition(rest)[2] != ""
    findings: list[dict] = []
    check_state._check_current_state_candidate(campaign, edited, campaign / "current_state.yaml", findings)
    assert findings == []


@pytest.mark.parametrize(
    "form",
    [
        "  pending_cold_targets:  # after the storm\n    - characters/orla.md\n    - places/old_dock.md",
        "  pending_cold_targets:\n  - characters/orla.md\n  - places/old_dock.md",
        "  pending_cold_targets:\n    - characters/orla.md\n# and the dock\n    - places/old_dock.md",
    ],
)
def test_the_waiting_targets_survive_a_hand_written_form(campaign: Path, form: str) -> None:
    path = campaign / "current_state.yaml"
    text = path.read_text(encoding="utf-8")
    assert text.count("  pending_cold_targets: []") == 1
    text = text.replace("  pending_cold_targets: []", form)
    waiting = ["characters/orla.md", "places/old_dock.md"]
    assert rpg_state._pending_targets(text) == waiting
    more = rpg_state._replace_pending_targets(text, [*waiting, "threads.md"])
    assert rpg_state._pending_targets(more) == [*waiting, "threads.md"]
    none = rpg_state._replace_pending_targets(more, [])
    assert rpg_state._pending_targets(none) == [] and "characters/orla.md" not in none and "places/old_dock.md" not in none


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("on   # a note", "on"),
        ("Room #4", "Room #4"),
        ("Room #4 # the back one", "Room #4"),
        ('"C:\\Games" # an escape JSON does not know', "C:\\Games"),
        ("'Orla's room'", "Orla's room"),
        ("a#b", "a#b"),
        ("# only a comment", ""),
        ("", ""),
        ("#4 Harbour Row", "#4 Harbour Row"),
        ('"old_dock" #2 on the map', "old_dock"),
        ("'old_dock' #2 on the map", "old_dock"),
        ("true #2026-12-01", "true"),
        ("locked #3", "locked"),
        ("0 #1st session", "0"),
        ("2026-12-01 #3rd try", "2026-12-01"),
        ("The old room #4", "The old room #4"),
    ],
)
def test_a_hand_written_scalar_keeps_its_text_and_loses_its_comment(written: str, read: str) -> None:
    assert plain_yaml.scalar(written) == read


@pytest.mark.parametrize(
    "line",
    [
        "  present_npcs: [{name: Orla, value: 2}, {name: Varn, value: 1}]",
        "  present_npcs: [[Orla, Varn], Mira]",
        "  present_npcs: ['tis Orla, 'twas Varn]",
        '  present_npcs: ["Unit" #7, Varn]',
    ],
)
def test_the_writer_leaves_a_list_of_other_things_alone(campaign: Path, line: str) -> None:
    text = (campaign / "current_state.yaml").read_text(encoding="utf-8").replace("  present_npcs: []", line)
    op = {"op": "list_add", "key": "current_scene.present_npcs", "items": ["Edda"]}
    with pytest.raises(owner_ops.OwnerOpError) as refused:
        owner_ops.apply_yaml_ops(text, [op], label="mutations[0]")
    assert refused.value.category == "candidate_invalid"


REMARKS = {
    "the lines of the items that stay": (
        "  present_npcs:  # tonight\n    - Orla # owes Mira\n    - 'Varn'  #2 in the watch\n    - Edda",
        [{"op": "list_remove", "items": ["Edda"]}, {"op": "list_add", "items": ["Mira"]}],
        "  present_npcs:  # tonight\n    - Orla # owes Mira\n    - 'Varn'  #2 in the watch\n    - \"Mira\"\n",
    ),
    "one item written twice": (
        "  present_npcs:\n    - guard # the tall one\n    - guard # the short one\n    - Edda",
        [{"op": "list_remove", "items": ["Edda"]}],
        "  present_npcs:\n    - guard # the tall one\n    - guard # the short one\n",
    ),
    "a comment goes with the last item it stands over": (
        "  present_npcs:\n  # the crew\n  - Orla\n  - Varn\n  # a guest\n  - Edda\n    # nobody else",
        [{"op": "list_remove", "items": ["Orla", "Edda"]}, {"op": "list_add", "items": ["Mira"]}],
        "  present_npcs:\n  # the crew\n  - Varn\n  - \"Mira\"\n    # nobody else\n",
    ),
    "a remark behind an inline list": (
        "  present_npcs: [Orla, Varn]  #2 of them",
        [{"op": "list_add", "items": ["Mira"]}],
        "  present_npcs:  # 2 of them\n    - \"Orla\"\n    - \"Varn\"\n    - \"Mira\"\n",
    ),
    "an emptied list": (
        "  present_npcs:  # tonight\n    # the crew\n    - Orla",
        [{"op": "list_set", "items": []}],
        "  present_npcs: []  # tonight\n",
    ),
    "an item of another kind": (
        "  present_npcs:\n    - {name: Orla, value: 2}\n    - Varn",
        [{"op": "list_remove", "items": ["Varn"]}],
        "  present_npcs:\n    - {name: Orla, value: 2}\n",
    ),
}


@pytest.mark.parametrize(("written", "ops", "left"), REMARKS.values(), ids=REMARKS)
def test_a_list_edit_leaves_what_it_was_not_asked_about(campaign: Path, written: str, ops: list[dict], left: str) -> None:
    text = (campaign / "current_state.yaml").read_text(encoding="utf-8").replace("  present_npcs: []\n", written + "\n")
    ops = [{"key": "current_scene.present_npcs", **op} for op in ops]
    edited = owner_ops.apply_yaml_ops(text, ops, label="mutations[0]")
    assert edited == text.replace(written + "\n", left)


@pytest.mark.parametrize("remark", ["# since the flood", "#2 on the map"])
@pytest.mark.parametrize("value", ["Mill", "old_dock", 4, None, "Room #4"])
def test_a_new_value_leaves_the_remark_beside_it(campaign: Path, value, remark: str) -> None:
    text = (campaign / "current_state.yaml").read_text(encoding="utf-8")
    assert text.count("  location: old_dock\n") == 1
    text = text.replace("  location: old_dock\n", f'  location: "Old Dock"   {remark}\n    # where the scene is\n')
    op = {"op": "set", "values": {"current_scene.location": value}}
    edited = owner_ops.apply_yaml_ops(text, [op], label="mutations[0]")
    (campaign / "current_state.yaml").write_text(edited, encoding="utf-8")
    expected = "null" if value is None else str(value)
    assert {name: read(campaign, edited) for name, read in SCALAR_READERS.items()} == {name: expected for name in SCALAR_READERS}
    assert f"  {remark}\n    # where the scene is\n" in edited


def test_a_key_that_holds_a_colon_is_read_past_it() -> None:
    text = 'player:\n  "Rank: sworn": 3 # of five\n  "Ties: old": [Orla]\n'
    ops = [
        {"op": "set", "values": {'player."Rank: sworn"': 4}},
        {"op": "list_add", "key": 'player."Ties: old"', "items": ["Mira"]},
    ]
    edited = owner_ops.apply_yaml_ops(text, ops, label="mutations[0]")
    assert edited == 'player:\n  "Rank: sworn": 4  # of five\n  "Ties: old":\n    - "Orla"\n    - "Mira"\n'


def test_a_numbered_remark_after_a_setting_does_not_stop_the_campaign(campaign: Path) -> None:
    for name, line, remark in (
        ("setup_profile.yaml", "ready_for_play: true", " #2026-12-01"),
        ("setup_profile.yaml", "experience_mode: rpg", " #1"),
        ("play_profile.yaml", "profile_status: locked", " #3"),
        ("current_state.yaml", "continuity_revision: 0", " #1st session"),
    ):
        text = (campaign / name).read_text(encoding="utf-8")
        assert text.count(line + "\n") == 1
        (campaign / name).write_text(text.replace(line + "\n", line + remark + "\n"), encoding="utf-8")
    assert repog_runtime.is_ready_rpg(campaign) and repog_runtime.state_summary(campaign)["revision"] == 0
    change = {"id": "c", "kind": "npc_state", "established_delta": "Calm now.", "owners": ["characters/witness.md"]}
    edit = {"path": "characters/witness.md", "ops": [{"op": "replace_section", "heading": "Current State", "text": "Calm."}]}
    payload = {
        "operation_id": "t-1",
        "expected_continuity_revision": 0,
        "boundary": "ordinary",
        "cause": "The Witness calmed down.",
        "resume_impact": "Keep it.",
        "changes": [change],
        "mutations": [edit],
    }
    assert rpg_state.commit_durable(campaign, payload)["continuity_revision"] == 1


def test_a_comment_after_a_setting_is_no_part_of_it(campaign: Path) -> None:
    setup = campaign / "setup_profile.yaml"
    setup.write_text(setup.read_text(encoding="utf-8").replace("setup_revision: 3", "setup_revision: 3 # locked"), encoding="utf-8")
    before = {item["rule"] for item in check_state.check_campaign(campaign, scope="full")["findings"]}
    assert "setup_number_invalid" not in before and "setup_state_invalid" not in before
    assert snapshot._yaml_top_values(setup.read_text(encoding="utf-8"))["setup_revision"] == "3"
    assert session_zero_state._top_scalar(setup.read_text(encoding="utf-8"), "setup_revision") == "3"


def test_a_dice_band_may_hold_a_comma_and_a_hash() -> None:
    profile = (
        "mechanics:\n  resolution:\n    dice: 2d6  # the usual pair\n    bands:\n"
        '      - {min: 10, label: "clean, # no cost"}\n      - {min: 7, label: success with a cost}  # the middle\n'
        "      - {min: 2, label: failure}\n"
    )
    lines = odds._resolution_lines(profile)
    assert [band["label"] for band in odds._parse_block(lines)["bands"]] == ["clean, # no cost", "success with a cost", "failure"]


def _card(campaign: Path, folder: str, slug: str, title: str, core: str) -> None:
    (campaign / folder / f"{slug}.md").write_text(
        f"# {title}\n\n## Agency Card\n\n- Tier: T2\n\n## Core\n\n- Status: {core}\n\n## Now\n\n- Waiting.\n", encoding="utf-8"
    )


def test_two_numbered_names_get_their_own_cards_and_the_numbered_room_its_note(campaign: Path) -> None:
    _card(campaign, "characters", "unit_7", "Unit #7", "guards the gate")
    _card(campaign, "characters", "unit_9", "Unit #9", "carries the lamp")
    (campaign / "places" / "room_4.md").write_text(
        "# Room #4\n\n## Core\n\n- Purpose: the clerk's desk.\n\n## Now\n\n- Lamps out.\n", encoding="utf-8"
    )
    _stored(campaign, "current_scene.present_npcs", ["Unit #7", "Unit #9"])
    _stored(campaign, "current_scene.location", "Room #4")
    capsule = scene_capsule.build_capsule(
        campaign, "I look around.", session_id="s", settings=repog_runtime.runtime_settings(campaign)
    )
    assert "guards the gate" in capsule and "carries the lamp" in capsule
    assert "no place note" not in capsule and "(no note)" not in capsule


def test_no_helper_reads_a_quoted_value_by_itself() -> None:
    """A second reader is how `Room #4` became `Room`: `plain_yaml` is the only one."""

    by_hand = ('split(" #"', "strip(\"'\\\"", "strip(\"\\\"'", "strip('\"\\'")
    sources = {path.name: path.read_text(encoding="utf-8") for path in TOOLS.glob("*.py")}
    found = {name for name, text in sources.items() if any(snippet in text for snippet in by_hand)}
    # Markdown text, not a stored value: alias lists and an acknowledged target.
    assert found - {"plain_yaml.py", "card_refresh.py", "check_content.py", "scene_capsule.py"} == set()
