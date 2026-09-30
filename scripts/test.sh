#!/usr/bin/env bash
# Canonical `manage.py test` invocation — keeps the .env-loading idiom in one place
# instead of the agent re-improvising it. Extra args (e.g. --verbosity 1) are passed through.
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
. ./.env
set +a

uv run python manage.py test "$@"
