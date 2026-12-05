# Language Packs

A language pack is a JSON file of word lists and patterns for one language.
RePoG's helpers use it to check replies (a phrase used too often, the Game
Master speaking for the player's character, a tracker value leaking into
prose), to fold names and words the way the language does, to keep the age
rule working in that language, and to give the model a short card on writing
that language naturally. A pack holds no story and no rules of play.

Packs ship today for German (`de`), English (`en`), Spanish (`es`), French
(`fr`), and Turkish (`tr`). The Turkish and English packs are the fullest;
the others hold the required and safety fields and are waiting for native
speakers.

## Where Packs Live

Each pack exists twice:

- `packs/languages/<code>.json` for the workspace edition;
- `claude-plugin/plugin/packs/languages/<code>.json` for the Claude Code plugin.

The plugin's copies are currently the newer ones (they carry later safety
terms and pattern fixes). Make your change in both, and when you touch a pack,
bring the older copy up to date as well.

`<code>` is the primary language subtag in lower case (`it`, `pt`, `pl`).
An optional `<code>.md` beside it holds longer writing guidance; English and
Turkish have one.

## Required Fields

The tests in `tests/test_lang_pack.py` and `claude-plugin/tests/test_lang_pack.py`
check every shipped pack:

| Field | What it holds | Rule |
| --- | --- | --- |
| `code` | The file's language code | Equals the file name |
| `name` | The language's English name | Not empty |
| `stopwords` | The most common function words | 80 to 200, each one word, unique after case folding |
| `pc_speech_patterns` | Regular expressions that catch the Game Master writing the player character's speech | At least one |
| `day_patterns` | Patterns for a tracker day count in prose ("on day 82") | At least one |
| `card` | Plain guidance on writing the language well, in English | 1 to 600 characters |

The file is UTF-8 without a byte-order mark, with LF line endings, and uses
only the keys the tests list in `KNOWN_KEYS`.

## Safety Fields

These keep the age rule working in your language: no character's romantic or
sexual relationship, past or present, begins before 18. A pack without them
leaves that check blind for every campaign in the language, so a new pack is
not merged without them.

| Field | What it holds |
| --- | --- |
| `age_patterns` | Patterns that read an age; each names its number group `(?P<age>...)` |
| `number_words` | Spelled-out numbers the age patterns may meet, as `{"word": value}` |
| `romance_terms` | Words for romantic or sexual relationships and acts |
| `affection_terms` | Words for affection that is not romantic on its own |
| `affection_guards` | Words that mark affection as family or friendship, so it is not read as romance |

## Optional Fields

Each one switches on a check for the language; leave out what you cannot fill
well.

| Field | What it holds |
| --- | --- |
| `casefold` | `"turkish"` for languages that keep dotted and dotless i apart; otherwise leave it out |
| `avoid_phrases` | Overused stock phrases: `{"phrase", "max_per_reply"}` or `{"phrase", "rolling_max"}` (over the last ten replies), never both, plus an optional `note` |
| `negated_description` | Patterns for descriptions built from negations ("not X, but Y") |
| `near_day_patterns` | Patterns for nearby day counts, naming `(?P<day>...)` |
| `pc_say_patterns` | Patterns for "you say", "you ask" written by the Game Master |
| `second_person_patterns` | Patterns for second-person narration, used when a campaign is told in the first or third person |
| `echo_patterns` | Patterns for a reply that repeats the player's words |
| `meta_words`, `meta_patterns` | Backend words that must never reach the player ("session log", "JSON") |
| `common_words` | Ordinary words that are also names, so a name check does not fire on them |
| `secret_words` | Words that mark a secret in notes |
| `gone_terms`, `ended_terms` | Words for someone gone or something ended |
| `calques` | Translated-English phrasings: `{"bad", "better"}` and an optional `pattern` |
| `gesture_families` | Stock gestures the model overuses: `{"id", "label", "patterns", "example"}`, ids in `[a-z0-9_]` |
| `dotless_i_words` | Words written wrongly with a dotless capital I (Turkish only) |

Every pattern is a Python regular expression and must compile. Lists hold
unique, non-empty strings.

## Adding A Language

1. Copy a pack with the same broad structure as yours (`de.json` for a
   language with plain case folding, `tr.json` for Turkish-style folding)
   and translate nothing literally: collect real usage. A word list from a
   corpus or a style guide is better than a list from memory.
2. Fill the required and safety fields. Test each pattern against a few
   sentences you wrote yourself.
3. Write the `card` for the model: three or four concrete rules a native
   writer would give, such as word order, forms of address, and the stock
   phrases to avoid.
4. Copy the file to both pack folders and add the code to `SHIPPED` in both
   test files.
5. Add the code to the languages listed under `# narration.language:` in
   each `play_profile.yaml` template: `campaign/`, `templates/campaign/`, and
   `claude-plugin/plugin/templates/campaign/`. A test checks that every
   shipped pack is listed there.
6. Optionally, teach the plugin's dice helper your language in
   `claude-plugin/plugin/tools/roll_dice.py`. With your words in
   `STAKES_KINDS` it can read stakes written in your language, and
   `DISPLAY_WORDS` and `BAND_PHRASES` word the dice line, which otherwise
   falls back to English.
7. Run both suites: `python -B -m pytest` and
   `cd claude-plugin && python -B -m pytest tests`. Other tests besides
   `test_lang_pack.py` read every shipped pack.

## Improving A Language

The German, Spanish, and French packs lack most optional fields. Adding
`pc_say_patterns`, `second_person_patterns`, `echo_patterns`, or
`gesture_families` from your own reading of replies in that language is one
of the most useful first contributions. Say in the pull request where each
entry came from, such as a style guide, a corpus count, or replies you reviewed.
