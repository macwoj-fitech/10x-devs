#!/usr/bin/env bash
# Canonical ruff invocation — one stable command string. Needs no .env: ruff never imports settings.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run ruff check "$@"
