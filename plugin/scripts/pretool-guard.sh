#!/bin/sh
# RePoG PreToolUse guard for the boundary curator and the continuity auditor.
#
# The hook runs only for Write, their one writing tool. Main-session writes
# pass straight through without starting Python. Only a call made inside the
# repog-curator subagent (its one staging file under
# campaign/.repog-runtime/curation/) or the repog-continuity-auditor subagent
# (its one findings file under campaign/.repog-runtime/continuity/) is checked.

input=$(cat)
case "$input" in
  *repog-curator* | *repog-continuity-auditor*) ;;
  *) exit 0 ;;
esac
. "$(dirname "$0")/hook-python.sh"
[ -n "$PY" ] || exit 0
printf '%s' "$input" | $PY -B "$(dirname "$0")/../tools/hook_entry.py" pretool 2>/dev/null
exit 0
