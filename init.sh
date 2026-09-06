#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

cp config.json.example config.json
uv run ./init_max_account.py
uv tool install .