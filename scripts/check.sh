#!/usr/bin/env bash
# Canonical `manage.py check` invocation — keeps the .env-loading idiom in one place
# instead of the agent re-improvising it. Extra args (e.g. --deploy) are passed through.
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
. ./.env
set +a

uv run python manage.py check "$@"
