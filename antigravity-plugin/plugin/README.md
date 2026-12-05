# RePoG

RePoG turns the Antigravity agent into a persistent Game Master for a
long-form solo roleplaying campaign, or into one persistent adult fictional
companion with a life of their own. The model interprets, portrays, and
narrates; small local helpers validate and save the campaign's state, so the
world remembers what happened across conversations. RePoG is for adults aged
18 or older.

## Requirements

- Google Antigravity (the app or the `agy` CLI).
- Python 3.10 or later on `PATH` as `python`. The helpers use only the Python
  standard library.

## Install

Clone or download https://github.com/tritonsan/RePoG, then install this
folder, `antigravity-plugin/plugin`:

```text
agy plugin install <path-to-RePoG>/antigravity-plugin/plugin
```

Antigravity copies the folder, so install again after updating your copy.

## Play

1. Create an empty folder for the campaign and open it as the workspace.
2. Ask: `Start a new RePoG campaign in this folder.`
3. Choose an RPG Campaign or an AI Companion and follow Session 0.

Keep one campaign per folder and one conversation per campaign at a time. In
a later conversation, say `Continue my RePoG campaign.`

## What The Plugin Runs And Writes

- **Skills:** `play` holds the RePoG contract and routing; `new` creates a
  campaign.
- **Local helpers:** Python scripts in `tools/` validate and save state inside
  the workspace's `campaign/`, including working files such as dice-roll
  receipts in `campaign/.repog-runtime/`. The agent runs them as commands from
  the workspace folder, and Antigravity asks before running them unless you
  allow them. JSON for a save goes through
  `campaign/.repog-runtime/payload.json`.
- **New campaign files:** `new` copies the blank template to `campaign/` and,
  only when it is missing, writes `.agents/rules/repog.md`, a short always-on
  rule for that workspace only that points later conversations at RePoG.
  Existing files are never overwritten.
- **Hooks:** two, both running `tools/antigravity_hook.py`. They do nothing
  outside a workspace that holds a plugin campaign, never stop your prompt or
  the reply, and nothing they read or write leaves your computer.
  - `SessionStart`: adds a short notice naming the play skill, the engine
    folder, and the helper command, and marks the scene capsule for a full
    refresh in `campaign/.repog-runtime/`.
  - `PreInvocation`: on the first model call for each of your messages in a
    ready RPG campaign, adds a scene capsule as a system message, matching
    names in your message against campaign notes: the scene, the cast in it
    and what each present character does not know, which cards fell behind
    the play, the scene place's card, secret holders by id, your standing
    directives, language guidance, open dice rolls, the campaign's revision
    and state keys, notes due for tidying, open continuity findings, and a
    `[limits]` line for a cast member whose note holds years under 18: those
    years are told only as a childhood. It keeps numbers and hashes in
    `campaign/.repog-runtime/antigravity_hook.json`, never the text of a
    message.
- **Optional local view:** the Dashboard server binds to `127.0.0.1` and starts
  only when you ask for it.
- **Left out:** image generation, the Companion View, browser-agent seats,
  supporting agents, the per-reply presentation lint, and the release and
  packaging tools. The Game Master tidies notes and runs continuity audits
  itself at a full distill.

## Runtime Switches

`campaign/play_profile.yaml` has a `runtime:` block; a missing switch takes
its default. Ask the Game Master out of character to change one. Every turn
saves first and replies last.

- `scene_capsule`: `on` (default) or `off`, the capsule added to each message.
- `boundary_curator`: `inline` (default) or `off`: the Game Master itself, or
  no one, tidies the notes a full distill flags.
- `presentation_lint`: `off` (default). This plugin has no hook that sees the
  finished reply yet, so the lint does not run.
- `card_refresh_after`: a number, default `8`; `0` turns it off. A card whose
  live sections have not been brought up to date while this many saved turns
  wrote or named it is marked as behind the play, and the next full distill
  brings it up to date. Every value a save replaces stays in the card's
  `## History`.
- `continuity_audit_every`: a number, default `40`; `0` turns it off. After
  this many saved turns since the last audit, the Game Master checks the
  records for facts told two ways before the next full distill.

## Adults Only, Content, And Safety

RePoG is for adults aged 18 or older. You choose the story's content in
Session 0. RePoG sets only the limits that protect minors: no one under 18
appears in any sexual or romantic context, backstory and hints included; no
graphic violence against children appears on the page; harm to a child is at
most mentioned or kept offscreen. No character's romantic or sexual
relationship, past or present, may begin before 18, and the helpers check
ages and dates for it. Every other setting, sexual content included, is yours
to choose, and you can add or tighten a limit at any time.

Whatever you approve stays subject to the content and safety policies of the
model running the session and its provider: they apply to every reply,
whatever a setting says, and may decline or soften part of one. Session 0
says so when you accept your settings.

The notice the Game Master gives before play, in English and Turkish:

> **Before you play.** RePoG is for adults 18+ only. You set this story's
> content settings in Session 0. The only limits RePoG sets itself concern
> children: no one under 18 appears in any sexual or romantic context, not
> even in a backstory or a hint; violence against children is never shown
> graphically on the page, and harm to a child is at most mentioned or kept
> offscreen. Everything you approve here remains subject to the content and
> safety policies of the model running this session and its provider: they
> apply to every reply, whatever a setting says, and may decline or soften
> part of one. You can add a limit or tighten one at any time, even mid-play;
> it takes effect at once and costs you nothing.

> **Oynamadan önce.** RePoG yalnızca 18 yaş üstü içindir. Bu hikâyenin içerik
> ayarlarını Session 0'da sen belirlersin. RePoG'un kendi koyduğu sınırlar
> yalnızca çocuklarla ilgilidir: 18 yaşından küçük hiç kimse, geçmiş hikâyede
> ya da imada bile, cinsel veya romantik bir bağlamda yer almaz; çocuklara
> yönelik şiddet sahnede ayrıntısıyla gösterilmez ve bir çocuğun başına gelen
> kötülük en fazla anılır ya da sahne dışında kalır. Burada onayladığın her
> şey, bu oturumu çalıştıran modelin ve sağlayıcısının içerik ve güvenlik
> politikalarına bağlıdır: Bu politikalar ayar ne derse desin her yanıtta
> geçerlidir ve bir yanıtın bir kısmını reddedebilir ya da yumuşatabilir.
> Oyunun ortasında bile istediğin an yeni bir sınır ekleyebilir ya da bir
> sınırı daraltabilirsin; hemen geçerli olur ve sana hiçbir bedeli olmaz.

## Privacy

The JSON files in `packs/languages/` are regular-expression word lists the
helpers match against campaign text; nothing in them is run as a command, and
no part of the plugin downloads or executes code. The hooks run only the
bundled Python helpers in `tools/`.

The plugin collects nothing and sends nothing to any service of its own. Its
helpers and hooks make no network calls, and it has no telemetry or accounts.
Web research happens only when you ask for it, through the agent's own web
tools. Campaign files stay in your workspace folder, and your conversation is
processed by the model you run under that provider's terms. The hooks read
campaign files and write only inside `campaign/`. RePoG's forget operation
removes campaign content; it does not erase Antigravity's own conversation
logs on your computer. A Companion remembers you only through plain files in
its `campaign/` folder that you can read, edit, or delete; nothing is kept or
profiled anywhere else.

## License

Apache License 2.0. See `LICENSE` and `THIRD_PARTY_NOTICES.md`.
