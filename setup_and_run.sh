#!/usr/bin/env bash
# One-shot setup + verification for VendorChain on macOS/Linux.
# Needs Python 3.11+ (macOS: `brew install python@3.12`).
set -euo pipefail
cd "$(dirname "$0")"
PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3,11))'; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Python 3.11+ not found. On macOS: brew install python@3.12"; exit 1; }
echo "Using $($PY --version)"
[ -d .venv ] || "$PY" -m venv .venv
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -e ".[dev]"
echo "== Tests";            pytest -q
echo "== Seed catalog";     vendorchain-seed
echo "== Evaluation";       rm -f data/eval.db
vendorchain-eval --fixture restaurant.json --fixture target_2013.json \
  --fixture target_2013_preincident.json --db sqlite:///data/eval.db --out data/eval_out
echo "Results in data/eval_out/. Start the web app with: source .venv/bin/activate && vendorchain-web"
