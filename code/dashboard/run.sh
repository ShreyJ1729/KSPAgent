#!/usr/bin/env bash
# Launch the KSP Agent Mission-Control dashboard (http://localhost:8200).
# The gateway must be running separately (cd ../gateway && uv run main.py).
set -euo pipefail
cd "$(dirname "$0")/.."          # code/
exec uv run python -m dashboard.server
