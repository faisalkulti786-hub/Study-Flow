#!/bin/bash
set -e
cd "$(dirname "$0")"
# Reuse an already installed environment if available on Faisal's Mac.
if [ -x "$HOME/Downloads/StudyFlow/.venv/bin/python" ] && "$HOME/Downloads/StudyFlow/.venv/bin/python" -c 'import flask,jwt,pandas,sklearn,xgboost; assert sklearn.__version__=="1.6.1"' 2>/dev/null; then
  export AUTO_OPEN_BROWSER=1
  exec "$HOME/Downloads/StudyFlow/.venv/bin/python" StudyFlow/app.py
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
.venv/bin/python -m pip install -r StudyFlow/requirements.txt
export AUTO_OPEN_BROWSER=1
exec .venv/bin/python StudyFlow/app.py
