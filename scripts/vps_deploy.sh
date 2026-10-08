#!/bin/sh
# Deploys one commit of money-allocation on the FROG VPS. Runs as root (Alpine busybox sh).
# Installed root-owned at /usr/local/sbin/deploy-money-allocation and reached only through the
# CI key's forced command; see context/changes/deployment/local-to-vps-deploy-instruction.md.
# Usage: deploy-money-allocation <40-hex-commit-sha>
set -eu

SRC=/opt/money-allocation/src
ENV_FILE=/etc/money-allocation.env
WHEEL_GLOB='/opt/wheels/mysqlclient-*.whl'
SERVICE=money-allocation
LOCAL_HEALTH_URL=http://127.0.0.1:20541/healthz
LOCK_FILE=/run/money-allocation-deploy.lock
# TLS terminates at FROG's proxy, so HSTS (W004) and SSL redirect (W008) are deliberately unset.
ALLOWED_WARNINGS="security.W004 security.W008"

say() { printf 'deploy: %s\n' "$*" || true; }
die() { printf 'deploy: %s\n' "$*" >&2 || true; exit 1; }

usage() {
    printf 'usage: deploy-money-allocation <40-hex-commit-sha>\n' >&2 || true
    exit 2
}

# Validate before any side effect: the argument is interpolated into su -c strings below.
[ "$#" -eq 1 ] || usage
sha=$1
[ "${#sha}" -eq 40 ] || usage
case $sha in
    *[!0-9a-f]*) usage ;;
esac

[ "$(id -u)" -eq 0 ] || die "must run as root"

# Shell-only: children still hit BrokenPipe on a closed channel, so never cancel a deploy run.
trap '' HUP PIPE

as_app() {
    su app -s /bin/sh -c "cd $SRC && $1"
}

as_app_env() {
    as_app "set -a; . $ENV_FILE; set +a; $1"
}

exec 9>"$LOCK_FILE"
say "waiting for deploy lock"
flock 9

as_app 'git fetch --quiet origin'
as_app "git merge-base --is-ancestor $sha origin/main" \
    || die "$sha is not an ancestor of origin/main; refusing to deploy"

# Recovery after a failed uv sync is to redeploy this commit, so record it first.
say "previous commit $(as_app 'git rev-parse --short HEAD')"
as_app "git checkout --quiet --detach $sha"

# uv.lock has no Linux mysqlclient wheel, so sync without it and install the prebuilt one after.
as_app 'uv sync --frozen --python-preference only-system --no-install-package mysqlclient'

wheel=
count=0
for f in $WHEEL_GLOB; do
    [ -e "$f" ] || continue
    wheel=$f
    count=$((count + 1))
done
[ "$count" -eq 1 ] || die "expected exactly one $WHEEL_GLOB, found $count"
as_app "uv pip install --no-deps '$wheel'"

# Never uv run here: it re-syncs and retriggers the mysqlclient compile.
as_app_env '.venv/bin/python manage.py migrate'
as_app_env '.venv/bin/python manage.py collectstatic --noinput'

# fd 9 closed so the daemon does not inherit the lock and block every later deploy.
rc-service "$SERVICE" restart 9>&-

# rc-service status can report started after a crash; only a real /healthz answer counts.
healthy=0
attempt=0
while [ "$attempt" -lt 15 ]; do
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$LOCAL_HEALTH_URL" || true)
    if [ "$code" = 200 ]; then
        healthy=1
        break
    fi
    attempt=$((attempt + 1))
    sleep 2
done
[ "$healthy" -eq 1 ] || die "$LOCAL_HEALTH_URL did not return 200 after restart"

check_output=$(as_app_env '.venv/bin/python manage.py check --deploy 2>&1') \
    || die "check --deploy failed: $check_output"
# Django exits 0 on warnings, so parsed IDs are the only gate; the count catches a missed ID.
summary=$(printf '%s\n' "$check_output" | grep '^System check identified' || true)
case $summary in
    *"no issues"*) reported=0 ;;
    *) reported=$(printf '%s\n' "$summary" | sed -n 's/^System check identified \([0-9][0-9]*\) issue.*/\1/p') ;;
esac
[ -n "$reported" ] || die "could not read the issue count from check --deploy: $check_output"
unexpected=
parsed=0
for id in $(printf '%s\n' "$check_output" | grep -oE '\([a-z_0-9]+\.[A-Z][0-9]+\)' | tr -d '()'); do
    parsed=$((parsed + 1))
    case " $ALLOWED_WARNINGS " in
        *" $id "*) ;;
        *) unexpected="$unexpected $id" ;;
    esac
done
[ "$parsed" -eq "$reported" ] \
    || die "check --deploy reported $reported issues but $parsed IDs were parsed: $check_output"
[ -z "$unexpected" ] || die "check --deploy reported unexpected warnings:$unexpected"

say "deployed $(printf '%.7s' "$sha")"
