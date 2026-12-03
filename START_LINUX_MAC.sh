#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo 'Install Python 3.10+ first'; exit 1; }
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c 'import flask' 2>/dev/null || .venv/bin/python -m pip install -r requirements.txt
export HOST=127.0.0.1 PORT=5000
printf 'Open http://127.0.0.1:5000 in your browser\n'
.venv/bin/python run.py
