#!/bin/sh
# RePoG PreToolUse guard for the boundary curator and the continuity auditor.
#
# The hook runs only for Write, their one writing tool. Main-session writes
# pass straight through without starting Python. Only a call made inside the
# repog-curator subagent (its one staging file under
# campaign/.repog-runtime/curation/) or the repog-continuity-auditor subagent
# (its one findings file under campaign/.repog-runtime/continuity/) is checked,
# and a check that cannot be made refuses the write.

input=$(cat)
case "$input" in
  *repog-curator* | *repog-continuity-auditor*) ;;
  *) exit 0 ;;
esac
# The call's own agent counts, not a file whose text mentions one: inside the
# written text every quote is escaped, so only the event's own field matches.
agent=$(printf '%s\n' "$input" | LC_ALL=C sed -n 's/.*"agent_type"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
case "$agent" in
  *repog-curator* | *repog-continuity-auditor*) ;;
  *) exit 0 ;;
esac
here=${0%[/\\]*} && [ "$here" != "$0" ] || here=.
. "$here/python.sh"
printf '%s' "$input" | repog_run hook_entry pretool 2>/dev/null ||
  printf '%s\n' '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "RePoG could not check this path, so the write is refused. Report that and stop."}}'
exit 0
