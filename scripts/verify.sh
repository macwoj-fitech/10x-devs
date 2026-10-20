#!/usr/bin/env bash
# Runs every gate (lint, typecheck, check, test, hooks-test) and prints one PASS/FAIL line per step plus a
# final VERDICT line. Full logs go to a /tmp/10x-verify.* dir, kept only on failure; the tail of a
# failing step is echoed. Exit code is non-zero if any step failed. stdin is closed so nothing can prompt.
# A SLOW: line (not a failure) is printed above VERDICT when the total exceeds VERIFY_SLOW_SECONDS.
# No `set -e` on purpose: every step must run even when an earlier one fails.
cd "$(dirname "$0")/.."

log_dir=$(mktemp -d /tmp/10x-verify.XXXXXX)
failed=0
slow_limit=${VERIFY_SLOW_SECONDS:-10}

for step in lint typecheck check test hooks-test; do
    started=$SECONDS
    if "scripts/$step.sh" > "$log_dir/$step.log" 2>&1 < /dev/null; then
        echo "PASS $step ($((SECONDS - started))s)"
    else
        echo "FAIL $step (exit $?, $((SECONDS - started))s) - full log: $log_dir/$step.log"
        tail -n 25 "$log_dir/$step.log"
        failed=1
    fi
done

# Agent terminals report "no output" for long commands; warn before that starts to bite.
if [ "$SECONDS" -gt "$slow_limit" ]; then
    echo "SLOW: gates took ${SECONDS}s (limit ${slow_limit}s). Try scripts/test.sh --parallel or --keepdb," \
        "and run scripts/verify.sh in async mode until it is fast again."
fi

if [ "$failed" -eq 0 ]; then
    rm -rf "$log_dir"
    echo "VERDICT: ALL GATES PASSED"
else
    echo "VERDICT: FAILED"
fi
exit "$failed"
