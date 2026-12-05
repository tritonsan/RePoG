---
name: new
description: Create a new, blank RePoG campaign in the current workspace folder. Use when the user asks to create, start, or set up a new RePoG campaign or companion here and the folder has no campaign/ folder yet.
---

# New RePoG Campaign

Create a campaign only in the current workspace folder, and only when the user
asked for a new RePoG campaign or companion here.

1. If `campaign/` already exists, create nothing. Tell the user that a
   campaign is already here, then continue it with the RePoG `play` skill.
2. If the folder holds other files or folders, name the folder and ask the
   user to confirm before creating anything. One empty folder per campaign
   keeps campaigns apart.
3. Give the user this two-sentence summary of the content notice, in their
   language: RePoG is for adults aged 18 or older, and the only limits it sets
   itself protect minors: no one under 18 in any sexual or romantic context,
   and no graphic violence against children. Every other content setting is
   chosen in Session 0 and stays subject to the content and safety policies of
   the model running the session. If the user says they are younger, create
   nothing and stop. Session 0 shows the full notice at its content step.
4. From the workspace folder, run
   `python -X utf8 -B "<engine>/tools/plugin_campaign.py" init .`, where
   `<engine>` is the plugin folder that holds this skill, two levels above
   this file. Describe the command briefly in the user's language, such as
   "Creating the campaign". If `python` is not found, try `python3`, then
   `py -3`; if none runs, tell the user that RePoG needs Python 3.10 or later
   and stop.
5. If the result reports `"ok": false`, tell the user plainly what failed,
   using its `failure_reason`, and stop.
6. Otherwise read the RePoG `play` skill in full and begin Session 0 as if the
   user had sent `Start RePoG and guide me through setup.` Keep any campaign
   idea or choice the user already gave.

The helper copies the blank campaign template into `campaign/`. When it does
not exist yet, it also writes `.agents/rules/repog.md`, a short always-on rule
for this folder only that points later conversations at RePoG. It never
overwrites an existing file.
