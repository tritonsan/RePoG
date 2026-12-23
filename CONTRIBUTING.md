# Contributing to RePoG

RePoG is a persistent solo RPG Game Master and AI Companion that runs inside
agentic coding tools. The model plays; small local Python helpers keep the
campaign's records consistent. Thank you for helping.

You do not need to know the whole engine to contribute. Most first
contributions fall into one of these, from the easiest:

1. **Report a bug** in a campaign you played, with a short synthetic
   example (see "Privacy" below).
2. **Improve a language pack**: word lists and patterns that keep replies
   natural in a language. Native speakers are the best reviewers we have.
   See [contributing/language-packs.md](contributing/language-packs.md).
3. **Write a world package**: researched reference material about a setting,
   which a player can draw on in Session 0. Original and public-domain worlds
   are especially welcome.
   See [contributing/world-packages.md](contributing/world-packages.md).
4. **Pick an issue labelled `good first issue`**: each one names the files to
   touch and what done looks like.
5. **Engine work**: helpers, checks, the Claude Code and Antigravity plugins. Open an issue
   first so we can agree on the shape before you write code.

## Repository Layout

| Path | What it is |
| --- | --- |
| `AGENTS.md`, `workflows/`, `briefs/`, `templates/`, `tools/` | The workspace edition: the contract the model follows and the standard-library helpers it runs |
| `packs/languages/` | Language packs for the workspace edition |
| `examples/` | Reference world packages (never loaded automatically) |
| `tests/` | Tests for the workspace edition |
| `claude-plugin/plugin/` | The Claude Code plugin edition: skills, hooks, agents, helpers, its own copy of the language packs |
| `claude-plugin/tests/` | Tests for the plugin |
| `claude-plugin/docs/design/` | Design notes for each plugin release |
| `antigravity-plugin/plugin/` | The Google Antigravity plugin edition: skills, hooks, helpers, its own copy of the language packs |
| `antigravity-plugin/tests/` | Tests for the Antigravity plugin |
| `contributing/` | The guides for language packs and world packages |
| `dev/` | The check that keeps the three editions in step, and its list of intentional differences |

The player ZIP that CI builds carries only the product folders, so tests,
examples, and these guides stay in the repository.

## One Core, Three Editions

The workspace and the two plugins ship on their own, so each folder holds its
own copy of the helpers, workflows, templates, and language packs. Change a
shared file in `claude-plugin/plugin/` (its test in `claude-plugin/tests/`),
then bring the copies along:

```sh
python dev/editions.py sync    # copies shared files, keeps each copy's line endings
python dev/editions.py         # says what is still out of step
```

`sync` writes over a copy only when its text is one the source has had, in a
commit or in an earlier `sync`. A change made in a copy instead is kept, and
`sync` names the file: carry over what should stay into the source, delete the
copy, and sync again.

What a host needs to be different is in each edition's `tools/edition.py`. A
text that differs on purpose is listed in `dev/editions.json` with the reason;
when its source changes, the check names it until you have carried over what
applies and run `python dev/editions.py reviewed PATH`. A test runs the same
check, so an edition cannot fall behind unnoticed.

## Setting Up

You need Python 3.10 or later. The player-facing helpers use only the Python
standard library; the development checks need two packages:

```sh
python -m pip install -r requirements-dev.txt
python -B -m pytest                       # workspace edition
python -B tools/verify_workspace.py       # the blank workspace is still valid
(cd claude-plugin && python -B -m pytest tests)        # Claude Code plugin
(cd antigravity-plugin && python -B -m pytest tests)   # Antigravity plugin
```

All four must pass before a pull request is merged; CI runs them on Linux,
Windows, and macOS. The Antigravity suite also runs
`agy plugin validate --strict` when the Antigravity CLI is installed.

## Ground Rules

- **Helpers decide nothing about the story.** A helper validates, applies,
  counts, and reports; it never calls a model, invents an event, or judges
  what a character would do. Semantic work belongs to the model, guided by the
  workflows.
- **Standard library only** for anything a player runs (`tools/`,
  `claude-plugin/plugin/tools/`, `antigravity-plugin/plugin/tools/`).
  Development-only code may use the packages in `requirements-dev.txt`.
- **Synthetic content only** in tests, docs, and examples. Never paste text
  from a real campaign: campaigns are private, and a player's notes are theirs.
- **Content rules are fixed.** RePoG is for adults. No one under 18 appears in
  any sexual or romantic context, backstory and hints included, and no
  graphic violence against children appears on the page. Changes that weaken
  either rule are closed.
- **Keep files byte-exact.** Some files are LF and some CRLF;
  `.gitattributes` pins the ones tests read, and `claude-plugin/` and
  `antigravity-plugin/` keep every byte as committed. Do not reformat or
  re-encode files you did not mean to change. The plugin's play skill must
  stay under 19,000 bytes (the Antigravity edition's under 21,000), and every
  plugin file under 256 KiB; tests check both.
- **Records structure stays English.** File names, headings, field labels,
  keys, and ids are English; a campaign's content is in its own language.

## Pull Requests

- One topic per pull request, with a short description of what changed, why,
  and how you tested it.
- A behaviour change comes with a test. A bug fix comes with a test that fails
  without the fix.
- Update the docs your change touches: the workflow or playbook the model
  reads, the README, or the design notes for plugin changes.
- AI-assisted contributions are welcome. You are responsible for every line:
  read it, run the tests, and make sure it says only what is true.

## Privacy

Bug reports help most with the smallest example that shows the problem.
Rewrite it with invented names and events before posting. Do not attach a
campaign folder, a transcript, or anything a player wrote unless it is yours
and you are happy for it to be public.

## License

RePoG is licensed under the Apache License 2.0. By contributing, you agree
that your contribution is licensed under the same terms. Third-party material
must be listed in `THIRD_PARTY_NOTICES.md` with its license.

## Getting Help

Open an issue with your question, or comment on the issue you are working on.
Small questions are welcome; nobody should guess their way through the engine
alone.
