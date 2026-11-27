#!/bin/bash
# Start OldPad Display on a Mac: double-click this file, or run `bash start-mac.command`.
cd "$(dirname "$0")" || exit 1
VENV=".venv-mac"

if [ ! -x "$VENV/bin/python" ]; then
  echo "First start: installing what OldPad Display needs (takes about a minute)..."
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 is not installed. Run:  xcode-select --install"
    echo "(or install it from https://www.python.org/downloads/), then try again."
    read -r -p "Press Enter to close."
    exit 1
  fi
  if ! python3 -m venv "$VENV" || ! "$VENV/bin/python" -m pip install --disable-pip-version-check -q -r requirements.txt; then
    echo "Setup failed. See the messages above."
    rm -rf "$VENV"
    read -r -p "Press Enter to close."
    exit 1
  fi
fi

exec "$VENV/bin/python" oldpad_display.py "$@"
