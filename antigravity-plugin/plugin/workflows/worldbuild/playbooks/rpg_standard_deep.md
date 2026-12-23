# RPG Standard And Deep Session 0

Load only after the router selects schema-v7–v8 RPG Standard or a
schema-v7-and-earlier Deep, together with `rpg_standard_modules.md`: that file
holds the modules, their immediate owners, the reciprocity invariants, the
preparation of the opening, and the turn protocol offer; this one holds their
accounting, the Deep packs, and the approvals.

Schema-v7 RPG Standard completes the 21-module reciprocity core in 21–30
content decisions. Set `question_target` inside that range and keep every pack
lifecycle list empty. Schema-v7 RPG Deep uses the same core plus only
triggered adaptive packs; set an initial target from 30–45 and do not exceed 45
without separately recorded extension approval.

An active schema-v1–v6 Standard/Deep campaign retains its legacy 17-module and
approval behavior unless the Player explicitly approves migration. Do not
silently restart or renumber an in-progress legacy interview.

The schema-v7 causal order is:

`campaign promise -> character seed -> character-aware world scaffold -> Deep expansion when selected -> two-way reciprocity pass -> design approval -> materialized preparation -> player-safe preparation review -> preparation approval -> readiness`

Schema-v9 Standard uses `rpg_standard_v9.md`; schema-v10+ uses
`rpg_standard_v10.md`. Both retain a single combined preparation
acceptance. They share the semantic modules in `rpg_standard_modules.md`; the
legacy accounting and split approvals here apply only to their recorded route.

# Decision Accounting

Each named module contains at least one content decision. The first accepted
completion of that decision increments `questions_completed`; a genuinely
separate follow-up may consume another decision within the route budget.
Revising an already completed decision increments `setup_revision` but never
increments `questions_completed` again.

Every accepted decision or revision is persisted in the same turn: write the
semantic owner, update `session_zero.md`, increment `setup_revision`, and sync
`play_profile.yaml.source_setup_revision`. Do not defer accepted module truth
to finalization and do not run full validation after every question.

The experience/depth gates do not count. Research execution, evidence review,
and every explicit source-scope or unavailable-source risk permission remain
budget-exempt separate turns and revisions. Deep checkpoints and extension
permissions are also control turns rather than hidden content decisions.

Modules 19, 20, and 21 complete only when the Player accepts the named review.
Displaying a proposal, draft, or prepared result does not itself count as
acceptance.

Each module is one decision boundary under the router's shared Player Chooses /
Coordinator Realizes / Player Reviews contract. A follow-up consumes another
decision only when it passes that contract's independent-follow-up test and the
route budget still has capacity; clarification, an `accept|mix|change` exchange,
implementation-field collection, and factual correction stay inside the module
already in progress. Never convert a semantic owner's field list into a
question list.

# Deep Activation And Completion

Activate packs only from accepted answers; append the pack to
`activated_packs` immediately when its trigger is established:

- persistent crew/company/base -> `group`;
- a `long_journey` or `episodic` declared reach, an explicit request for character
  depth, or detailed identity/inner life/change arc -> `character_foundation`.
  A character who carries a long campaign needs the deep layer, so do not wait
  for the Player to ask for it;
- substantially original society/law/economy/culture/metaphysics/history ->
  `world_fabric`;
- exploration/travel/routes/sandbox/survival logistics -> `location_network`;
- politics/intrigue/contested information -> `faction_information`;
- a `long_journey` or `episodic` declared reach, or explicit multi-arc
  promises/setup-payoff/climax/endings -> `campaign_architecture`;
- tactical resources/stats/conditions/clocks/detailed growth ->
  `mechanics_progression`;
- canon/real-world/hard-science source sensitivity -> `source_grounding`.

Do not activate Group for a solo campaign without a persistent collective or
World Fabric merely because all campaigns have a world.

## Pack Owners

| Deep pack | Immediate owners |
| --- | --- |
| `character_foundation` | `character_foundation.md`, player/ties, personal places/relationships and change line |
| `group` | `group.md`, relevant faction/place notes, relationships and player ties |
| `world_fabric` | world, truths, issues and only relevant faction/place notes |
| `location_network` | location graph, places, travel/world domains and cast availability |
| `faction_information` | faction notes, knowledge, relationships, issues/domains |
| `campaign_architecture` | threads, issues, progression and closure/carry-forward promises without fixing a plot |
| `mechanics_progression` | approved profile modules, system/rules/progression and optional mechanics state |
| `source_grounding` | dossier, boundaries, palette and supported world truth |

### `character_foundation` Structure

Create `character_foundation.md` with a fixed structure so depth does not depend
on improvisation. Its sections: inner contradiction—what they want set against
what they would never admit; what they fear losing; relationships that already
exist now; a private routine or place that is theirs; the change line, meaning
what growth would look like and what would break them; and formative pressure
limited to what the Player chooses to reveal. Under fully player-owned
authorship the Player writes the interior sections and the coordinator only
records them; protected facts stay closed until the Player opens them.

### `group` Resolution

Resolve `group` as a companion contract rather than a roster, and do not assume
the company forms in one place or at one time. It is assembled over the course of
play: this decision fixes intent and shape, never a membership list. Say that
plainly, and scale it to the declared reach—on a long or episodic reach the
company may stay incomplete for a long stretch, and an empty seat then is runway
rather than a gap to fill during setup. A single companion at the opening, or
none, is a complete answer.

Ask four things in plain language: what kinds of companions the Player wants
beside them and what kinds they do not want; whether a limit applies,
distinguishing one the setting imposes—berths, party size, a bond that only holds
so many—from one the Player chooses, with open-ended as a real answer; how
companions are expected to arrive, keeping room for one the Player never planned;
and how much control they want over investment in a companion.

Control has a boundary the existing ally policy sets: a companion keeps their own
will. The Player may decide whether to spend a reward on them, what to offer, and
what to ask of them, but not what they want. Offer that control as deciding,
suggesting, or leaving growth to the companion, and say plainly that the last word
on their motives is never the Player's.

Create `group.md` with a fixed structure: the company's purpose and the Player's
intent for it; the limit and whether the setting or the Player set it; roles or
temperaments wanted and unwanted; how members are expected to join; what holds it
together and what would break it; its base or vessel if it has one; its identity
such as a name, mark, or flag; the accepted control policy; current members; and
how departure or loss is handled under the accepted consequence stance.

### `world_fabric` Resolution

A materialized World Operating Model describes how the world produces consequences,
not what the world contains. Restating the premise—its era, its tone, what exists in
it—leaves the section unmaterialized however long it runs, and placeholder text left
in place fails outright. Derive the model from accepted answers and write how power is
held and lost, how law or custom actually reaches a particular person, what money or
obligation buys, how knowledge travels and how fast, and where any metaphysics stops.
Every line should let a scene be adjudicated without further invention. Keep it to
what was accepted rather than what the genre usually assumes.

### `location_network` Resolution

`location_graph.md` asks for per-edge travel cost, access, visibility, ordinary
traffic, conditions, and whether the Player knows the route, so resolving this pack
by inventing all of it silently takes the network away from the Player, while asking
how travel should work in the abstract produces the passing remark module 11 warns
about. Split it instead: the Player owns three decisions and the coordinator fills
the edges.

Before offering options, derive how movement actually behaves in this setting and
period—what carries people, what the terrain or medium costs them, how reliable maps
and directions are, and who watches movement—then phrase the three decisions in that
setting's own terms rather than generic ones.

- Whether distance costs anything: travel is a cut to arrival, or it spends time and
  resources without becoming a scene, or the route is itself a place where things
  happen. This is what gives the travel column teeth.
- Whether the map is known or discovered: the Player starts with a working sense of
  what is reachable, or the network reveals itself through play. This sets the
  player-known column at setup.
- Whether movement can be traced: whether going somewhere leaves something others can
  act on, which drives visibility and conditions and matters most when the character
  is being sought.

Fill individual edges yourself from the accepted answers and existing place notes,
and let the Player name any route they specifically care about. Remove the example
row and keep endpoints resolvable to a place note or an explicitly incidental
current location. Record one-way, closed, costly, watched, or unknown connections
when established causes justify them; no artificial asymmetry is required.

### `faction_information` Resolution

Do not manufacture a faction where the accepted answers established only a person or a
pressure: a single dangerous individual belongs in a character note, and an
uncoordinated condition belongs in `issues.md`. When a faction is real, its note has to
carry what it knows, what it believes wrongly, and what it refuses to share, because
this pack exists for contested information and a faction whose knowledge is unrecorded
is a name rather than a participant. Give its reach the same kind of edges the location
layer uses, so its influence can be reached, avoided, or exceeded instead of hanging
over everything as atmosphere.

### `mechanics_progression` Resolution

This pack translates rather than interviews. Modules 6, 11, and 15 already collected
the Player's answers; the pack's work is turning them into the named module set and
the tracking field each module requires, and doing it before design approval instead
of discovering the coupling at validation. Re-read the accepted answers to derive the
set—never infer it from the world or from what the setting usually does.

- Supplies that are counted rather than assumed -> `strict_consumables`, with
  quantified or encumbrance inventory tracking.
- Injury or loss that persists past the scene -> `wounds`, with conditions wound
  tracking.
- Travel presented as lived passage rather than arrival -> `structured_travel`, with
  route_time travel tracking.
- Any use of dice at all -> `dice_resolution`, with a dice mode other than
  judgment_only.
- Pressure that advances on its own between scenes -> `clocks`.
- A separate pool for abilities the ordinary axes cannot describe ->
  `abilities_costs`.
- A finite pool the Player spends and must replenish -> `bounded_resources`.
- Numeric stat axes -> numeric resolution grounding.

Enable mechanics state whenever any approved module is stateful, meaning anything
beyond `dice_resolution` on its own. Record every promise that maps to no module as a
narrative commitment in the progression record: a wholly verbal system is a legitimate
outcome, but it has to be written down as one or it lapses without anyone noticing.
Where an accepted answer and a module requirement conflict, do not quietly change the
tracking field and do not quietly drop the module—return to the Player with the
conflict stated plainly.

Materialize the accepted advancement cadence as a concrete value in
`play_profile.yaml`. Cadence is a separate decision from how advancement is presented,
and leaving it unset leaves the whole progression layer unenforceable no matter how
carefully the rest was chosen.

### `campaign_architecture` Resolution

This pack deepens an Arc Compass that module 17 already filled for the first act;
it is not what creates one. Its own work is the multi-arc layer—promises that
outlive this act, setups whose payoff belongs to a later one, and how the campaign
could end. Keep that optional campaign layer in `threads.md` / Campaign Horizon,
separate from the identified current Arc Compass. The current act may cite it or
remain independent; the link follows actual Player interests rather than requiring
every scene to serve one main plot.

Do not interview the Player through Arc Compass field names, for the same reason
module 14 forbids interviewing through entity schema fields: asked directly, setups
and climax conditions produce either confusion or a pre-written story, and this pack
is bound to shape a campaign without fixing a plot. Ask instead what the Player wants
to find out and what they want the campaign to put to the test, then derive the
compass from what they say.

- Dramatic question: derive it from the character premise and the Player's stated
  interest, and phrase it so both answers stay live. Test it by asking whether the
  opposite answer would still leave a campaign worth playing; if it would not, the
  question is a plot in one sentence and has to be rewritten.
- Active pressures: reference `issues.md` and `world_dynamics.md` rather than
  restating them, since those own systemic problems and offscreen movement.
- Setups awaiting payoff: record what is already planted and available—an unresolved
  capability, a debt, a piece of knowledge someone holds—not what will happen. Use
  the selective Planted Expectations lifecycle in `threads.md`: unshown possibilities
  remain `prepared`, and a planted entry cites actual shown evidence and audience.
  Leave the payoff unscheduled; transformation or retirement are valid.
- Climax availability conditions: state what must be true for a climax to become
  reachable, never when it occurs, and keep every condition something the Player can
  move toward or away from.
- Closure conditions: tie them to the current Act id's open dramatic question.
  Reward cadence is a separate decision under `advancement.md`, never a reason
  to keep a resolved act open or close an unanswered one.
- Player interest signals: record only what the Player has actually expressed, never a
  prediction of what they will enjoy, and update the field from play.

### `source_grounding` Resolution

Resolve the research gate instead of leaving it pending: the dossier's status has to
record a decision consistent with the accepted canon stance and research mode. Keep
verified material separate from what stays uncertain, and name the specific questions
left open so play can reopen them deliberately rather than improvising across a gap.
Where the source is silent, record the silence as silence—filling it quietly converts
an open question into a false certainty that contradicts the source later, which is the
failure this pack exists to prevent.

## Dependency-Safe Schedule

Pack work no longer waits blindly until after the whole core:

- `source_grounding` resolves before dependent Canon, Palette, or World Truths
  are locked;
- `character_foundation` resolves after modules 4–5 and before any dependent
  personal place, relationship, or world design is treated as final;
- `world_fabric`, `location_network`, and `faction_information` resolve after
  their scaffold inputs exist and before the reciprocity design is approved;
- `group` resolves once character/group intent and relevant world handles exist;
- `mechanics_progression` resolves after modules 6 and 15 supply its inputs;
- `campaign_architecture` resolves after issues/progression and before design
  approval.

Normally every activated pack is resolved before module 16. The absolute gate
is module 19: no Deep reciprocity design approval while an activated pack is
unresolved.

Append a pack to `completed_packs` only after all accepted pack decisions are
persisted in their owners and its readable completion summary is shown. Use
`defaulted_packs` only when an already activated pack is resolved through
explicitly displayed and accepted defaults. A design change or pack revision
after module 19 clears both approval fields and returns to the design review.

At each 8–10 decision boundary, run the checkpoint **before** asking the next
content question: show locked choices, open packs, ordinary defaults, and
approximate remainder, then set `last_checkpoint` to the current count. Treat it as
part of the sequence rather than an optional summary, because it is the only place
an overdue pack becomes visible on its own. When the checkpoint shows a pack that is
already due, resolve that pack before continuing the module order, and run a
checkpoint before requesting design approval whenever one is outstanding. Validation
flags a missing checkpoint after eight decisions, and treats it as an error once the
campaign is content-ready. Adjust `question_target` within 30–45 as triggered work becomes known.
Before opening work beyond 45, obtain explicit extension permission and set
`deep_extension_approved: true`; never pre-authorize it.

# Revision-Bound Approval Contract

Before module 19, keep both approval fields null. Module 19 acceptance persists
the review, increments `setup_revision`, and sets
`design_direction_approved_revision` to that resulting current revision.
`preparation_approved_revision` remains null.

After design approval, materialize the approved preparation while
`ready_for_play: false`. Module 20 acceptance is persisted at a newer revision.
Module 21 acceptance increments the revision again, sets
`preparation_approved_revision` to that current revision, and sets
`defaults_reviewed: true` only when the displayed ordinary defaults/deferrals
were part of the approval.

- Revising modules 1–19 or any Deep pack clears both approvals.
- Revising only materialized preparation without changing approved design
  clears preparation approval and repeats modules 20–21.
- Revising a completed decision never adds another completed decision.
- Stale preparation approval cannot pass preflight or readiness.
- Final fields and derived projections do not advance `setup_revision`.

# Standard/Deep Finalization

After module 21 records preparation approval at the current setup revision,
load `finalization.md`. Schema-v7 Standard/Deep finalization must not perform
first-time world/cast/opening synthesis. It runs draft preflight, locks final
profiles/readiness without advancing the setup revision, builds approved
projections, takes the starting snapshot, and runs the aggregate check.

A substantive correction returns to modules 20–21, or to module 19 when design
or Deep-pack truth changed. Legacy schema-v1–v6 Standard/Deep campaigns retain
their existing finalization route unless explicitly migrated.
