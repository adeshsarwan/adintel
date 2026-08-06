#!/usr/bin/env bash
set -euo pipefail
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python main.py migrate
python main.py validate
printf '\nStart UI with: source .venv/bin/activate && python main.py serve --reload\n'
