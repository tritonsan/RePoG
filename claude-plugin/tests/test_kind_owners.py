"""Every owner a change kind requires must be a path the writer accepts as an owner."""

from __future__ import annotations

import rpg_state


def test_every_required_owner_is_an_owner_path() -> None:
    for _, owner in rpg_state.KIND_AUTHORITY_TOKENS:
        assert owner in rpg_state.ROOT_OWNER_FILES, owner


def test_clue_and_secret_kinds_are_knowledge() -> None:
    assert rpg_state._required_authorities("clue") == ["knowledge_boundaries.md"]
    assert rpg_state._required_authorities("secret_revealed") == ["knowledge_boundaries.md"]
