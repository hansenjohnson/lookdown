#!/bin/bash
# Starts the program in this window. Close the window or press Ctrl+C to stop it.
# The first time, it also sets up Python packages (needs internet).
cd "$(dirname "$0")" || exit 1
xattr -dr com.apple.quarantine . 2>/dev/null
NAME=$(sed -n 's/^NAME = "\(.*\)".*/\1/p' app/branding.py)
PY_OK='import sys; v = sys.version_info; sys.exit(0 if (3, 10) <= v[:2] <= (3, 15) and v.releaselevel == "final" else 1)'
pick_python() {
  for c in python3.13 python3.14 python3.15 python3.12 python3.11 python3.10 \
           /Library/Frameworks/Python.framework/Versions/3.1{3,4,5,2,1,0}/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$HOME/miniconda3/bin/python3" python3; do
    p=$(command -v "$c" 2>/dev/null) || continue
    "$p" -c "$PY_OK" 2>/dev/null && { echo "$p"; return 0; }
  done
  return 1
}
if [ ! -x .venv/bin/python ]; then
  echo "Setting up $NAME for the first time. This needs internet and takes a minute..."
  PY=$(pick_python) || { echo "$NAME needs Python 3.10 to 3.15, and none was found."
    echo "Install Python 3.13 from https://www.python.org/downloads/ and open this file again."; read -r; exit 1; }
  echo "Using $("$PY" -V 2>&1) ($PY)"
  "$PY" -m venv .venv || { echo "Couldn't set up Python. See the messages above."; read -r; exit 1; }
fi
.venv/bin/python -c "$PY_OK" 2>/dev/null || echo "Warning: $NAME was set up with $(.venv/bin/python -V 2>&1), which it isn't tested with. If it misbehaves, delete the .venv folder here and open this file again."
# the exact, tested package versions (requirements.lock): installed the first time, and again when a new version needs others
if ! cmp -s requirements.lock .venv/requirements.installed; then
  echo "Installing the Python packages this version needs..."
  if .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.lock; then cp requirements.lock .venv/requirements.installed
  else echo "Couldn't install the Python packages. Check the internet connection and open this file again."
    [ -f .venv/requirements.installed ] || { read -r; exit 1; }; fi
fi
# a double-clickable icon (Applications and the Desktop), made the first time and again if this folder moves
.venv/bin/python -m app --install-shortcut --if-needed
.venv/bin/python -m app "$@" || read -r
