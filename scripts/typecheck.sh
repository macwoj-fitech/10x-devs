#!/usr/bin/env bash
# Canonical mypy invocation — one stable command string. Needs no .env: mypy never imports settings.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run mypy "$@"
