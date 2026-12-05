# RePoG for Google Antigravity (development project)

`plugin/` is the plugin exactly as Antigravity loads it. Everything else here is
for development and is never shipped. Player instructions are in
`plugin/README.md`.

- Install from this folder: `agy plugin install plugin`.
- Check the package the way the Marketplace does:
  `agy plugin validate plugin --strict`.
- `tests/`: the pytest suite for the helpers, the hook adapter, and the
  package (`python -B -m pytest tests`). It runs the strict validation too
  when `agy` is installed.
- Design notes for each release live with the Claude Code edition, in
  `claude-plugin/docs/design/` of the RePoG repository.

This edition shares its engine with the RePoG Claude Code plugin and is
developed as a branch of that plugin's project: engine fixes arrive by merging
it. Delete any `docs/` folder such a merge brings in; the notes are kept only
there. What differs here is the Antigravity package (`plugin.json`,
`hooks.json`, `tools/antigravity_hook.py`, `tools/launcher.py`), the play skill,
and the content defaults.
