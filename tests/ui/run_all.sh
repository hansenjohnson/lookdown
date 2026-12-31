#!/bin/sh
# Every browser walkthrough, in order (the first makes the project the others use). See README.md.
cd "$(dirname "$0")" || exit 1
PY=${PYTHON:-python3}
fail=0
for t in ui_walkthrough frames_clips vessel thermal saving_units native_dialogs markup popout team; do
  if [ "$t" = native_dialogs ] && [ "$(uname)" != Linux ]; then echo "== $t: skipped (Linux only)"; continue; fi
  echo "== $t"
  "$PY" "$t.py" || { fail=1; [ "$t" = ui_walkthrough ] && break; }
done
[ $fail = 0 ] && echo "== all walkthroughs passed" || echo "== some walkthroughs failed"
exit $fail
