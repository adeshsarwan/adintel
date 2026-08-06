#!/usr/bin/env bash
set -euo pipefail
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
python3 -m venv "$TMP/venv"
. "$TMP/venv/bin/activate"
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt
python - <<'PY'
import httpx, psycopg
from PIL import Image
from app.db.migrations import discover
assert discover(), "No migrations found"
print("clean-venv dependency import test: PASS")
PY
