# Sourced by the RePoG scripts, which set `here` to this folder:
# `repog_run HELPER [ARGUMENTS...]` runs tools/HELPER.py with the first usable
# Python 3.10 or later and returns its exit status, or 127 when there is none.
#
# No candidate is probed before it runs: every prompt and save would pay for a
# second start of Python, a noticeable fraction of a second on Windows.
# tools/start.py refuses an old Python before anything is read, so the next
# candidate still gets the whole input.
#
# The helper runs beside this shell, which only waits: a signal that stops the
# launcher is passed on, so a save that was called off does not land later.

# UTF-8 for files, pipes, and the console, whatever the Windows code page is.
PYTHONUTF8=1
PYTHONIOENCODING=utf-8
export PYTHONUTF8 PYTHONIOENCODING

# repog_run passes standard input on; a script may have been started without one.
{ true 3<&0; } 2>/dev/null || exec </dev/null

# Set repog_found to the first real program NAME on PATH. `command -v` inside
# `$(...)` would say the same after starting a subshell, about 30 ms each on
# Windows.
repog_find() {
  repog_found=
  repog_ifs=$IFS
  IFS=:
  set -f
  for repog_dir in $PATH; do
    # The Windows Store alias only opens the Store; skip its folder.
    case "$repog_dir" in "" | *WindowsApps*) continue ;; esac
    if [ -f "$repog_dir/$1" ] && [ -x "$repog_dir/$1" ]; then
      repog_found=$repog_dir/$1
      break
    fi
  done
  set +f
  IFS=$repog_ifs
  [ -n "$repog_found" ]
}

repog_run() {
  repog_stopped=
  trap 'repog_stopped=1; kill "$!" 2>/dev/null' HUP INT QUIT TERM
  for repog_name in python3 python py; do
    repog_find "$repog_name" || continue
    repog_flag=
    [ "$repog_name" != py ] || repog_flag=-3
    # Without <&3, a command started with & would read /dev/null.
    "$repog_found" $repog_flag "$here/../tools/start.py" "$@" <&3 3<&- &
    [ -z "$repog_stopped" ] || kill "$!" 2>/dev/null
    wait "$!" && return 0
    repog_status=$?
    [ -z "$repog_stopped" ] || return 143
    [ "$repog_status" -ne 86 ] || continue # tools/start.py: too old
    # The failure is the helper's own, unless this Python cannot start any.
    "$repog_found" $repog_flag "$here/../tools/start.py" </dev/null >/dev/null 2>&1 && return "$repog_status"
  done
  return 127
} 3<&0
