#!/bin/sh
# Run one bundled RePoG helper with Python 3.10 or later.
#
#   sh repog.sh <helper> [arguments...]
#
# <helper> names tools/<helper>.py inside this plugin; the arguments, standard
# input, and exit status pass through unchanged. Failures of the launcher
# itself print the same typed JSON shape that the helpers use.

fail() {
  printf '{"ok": false, "failure_category": "%s", "failure_reason": "%s"}\n' "$1" "$2"
  exit "$3"
}

[ "$#" -ge 1 ] || fail helper_invalid "usage: sh repog.sh <helper> [arguments...]" 2
case "$1" in
  '' | *[!A-Za-z0-9_]*) fail helper_invalid "helper names use only letters, digits, and underscores" 2 ;;
esac

here=${0%[/\\]*} && [ "$here" != "$0" ] || here=.
[ -f "$here/../tools/$1.py" ] || fail helper_invalid "unknown helper: $1" 2
. "$here/python.sh"
repog_run "$@"
status=$?
[ "$status" -ne 127 ] || fail python_missing "RePoG needs Python 3.10 or later on PATH as python3, python, or py" 127
exit "$status"
