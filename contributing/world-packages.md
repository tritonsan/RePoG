# World Packages

A world package is researched reference material about one setting: how its
canon is ranked, how the world works, where play can start, who holds power,
what a group can choose in Session 0, who knows what, and where every claim
came from. It lives under `examples/` and is reference only. Nothing in the
workflows loads it, the player ZIP leaves it out, and none of it becomes
campaign truth until a player chooses parts of it in Session 0 and those parts
are written into `campaign/`.

The catalog is in [`examples/INDEX.md`](../examples/INDEX.md).

## What We Welcome

- **Original worlds.** A setting you made yourself, with its own premise,
  pressures, and places. Your words, your world, licensed with the rest of the
  repository.
- **Public-domain settings.** Myths, folklore, and classic fiction whose
  sources are in the public domain in the United States and where you live.
  Name the editions or translations you used; a modern translation can still
  be under copyright even when the original is not.
- **Fixes to the existing packages.** A corrected claim with its source, a
  newer source snapshot, a missing knowledge layer, a frame that does not
  depend on a famous character.

A package about a commercial franchise needs an issue first, so we can agree
on its scope before you spend research time on it. The packages already in
`examples/` show the standard it must meet.

## The Package Contract

- Reference only. A package never overrides `AGENTS.md`, the workflows, a
  locked profile, or an accepted campaign file, and `campaign/` stays the only
  campaign root.
- It proposes; Session 0 chooses. Defaults, regions, pressures, and opening
  frames are offers until the player picks them.
- The player authors their character: identity, ties, beliefs, boundaries, and
  any open creative decision. A package gives prompts, never answers.
- Starting play takes only what the chosen opening needs, not the whole
  setting.
- Every canon claim carries its source, confidence, how likely it is to change,
  and whether it is a spoiler.

## Files

Each package is a folder `examples/<name>/`, named in lower case with
underscores, holding ten Markdown files. [`examples/dune/`](../examples/dune/)
is a good model.

| File | What it holds |
| --- | --- |
| `manifest.md` | Package id, display name, category, setting classification (one of those listed in `templates/campaign/research_dossier.md`, such as `canon_existing_world` or `fully_original`), content version, source snapshot date, language, default rules assumption, and the default era, locale, and frame it proposes; its authority (reference only, never auto-loaded); the promise to the player; what is fixed, what the campaign instance supplies, and what the player authors; the file inventory |
| `canon_policy.md` | The source hierarchy, continuity choices and eras, how conflicts between sources are settled, and the claims left open |
| `world_operating_model.md` | How the world works: durable truths, causes, everyday life, economy, technology, violence and its limits |
| `regions.md` | Places a campaign can start, as short cards |
| `factions.md` | Institutions and groups: motives, methods, limits, and how to place them in a local story |
| `campaign_frames.md` | Original opening situations, each with an id such as `dune-frame-dry-ledger` |
| `session_zero_options.md` | Spoiler-safe choices, the kinds of character a player can be, and the prompts the player answers |
| `knowledge_layers.md` | Who may know what, safe wording for secrets, and what a reveal needs |
| `source_provenance.md` | Source register, claim index, confidence, limits of the research, and attribution |
| `adaptation_notes.md` | How a chosen package maps onto campaign files, what to prune, and a checklist |

Then add the package to the catalog in `examples/INDEX.md`, in the same shape
as the entries already there.

## Sources And Copyright

- **Write in your own words.** Store no text copied from a source: no
  passages, rules text, stat blocks, item lists, maps, artwork, or
  transcripts. Summarize what is true in the setting; do not reproduce how a
  book or game says it.
- **Cite every claim.** Each source gets an id in `source_provenance.md`
  (`src-<package>-<short-name>`) with title, author or publisher, date, a link
  where one is public, what you used it for, and your confidence. Each claim in
  the claim index names its source ids.
- **Fan wikis are leads, not authorities.** Confirm a claim in a primary or
  licensed source before relying on it, or mark it low confidence.
- **Your original content stays original.** Houses, towns, characters, and
  frames you invent must not change, preempt, or secretly cause published
  events when the package keeps close to canon.
- **Name the owner.** A package about someone else's world ends
  `source_provenance.md` with a notice that its names and lore belong to their
  owners, that the package paraphrases and records provenance, and that it
  grants no license. The existing packages show the wording.

## Content Rules

A package follows the same rules as everything else in RePoG:

- RePoG is for adults. No one under 18 appears in any romantic or sexual
  context, backstory and hints included. Where a setting is full of young
  people, such as a school, frames and options keep them out of that context
  and make player characters adults by default.
- No graphic violence against children appears on the page.
- Where a setting draws on real cultures or faiths, say so in
  `canon_policy.md` or `adaptation_notes.md` and note what needs care.

## Before You Open A Pull Request

No test reads package content, so review is by hand. Check that:

- all ten files exist and `manifest.md` links each one;
- `examples/INDEX.md` lists the package;
- no passage is copied from a source, and every claim in the claim index
  names a source id;
- frames and options leave the player's character to the player;
- `python -B -m pytest` and `python -B tools/verify_workspace.py` still pass.

In the pull request, say which sources you read in full and which you only
skimmed, so reviewers know how far to trust each claim.
