#!/usr/bin/env bash
# Runs the agent quality-gate tests (.github/hooks/test_quality_gate.py). Needs no DB and no .env:
# the tests stub uv and run the hook in throwaway repos. Extra args are passed through.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run python -m unittest discover -s .github/hooks -p 'test_quality_gate.py' "$@"
