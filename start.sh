#!/bin/sh
# Mac・Linux用の起動： ./start.sh （Windowsは start.bat）
cd "$(dirname "$0")" || exit 1
if ! cmp -s requirements.txt .venv/installed.txt; then
  [ -x .venv/bin/python ] || python3.12 -m venv .venv || exit 1
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt || exit 1
  cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python run.py
