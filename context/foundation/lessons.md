# Lessons Learned

> Append-only register of recurring rules and patterns. Re-read at start by /10x-frame, /10x-research, /10x-plan, /10x-plan-review, /10x-implement, /10x-impl-review.

## Check for non-deterministic signal/closure wiring before trusting local tests

- **Context**: Creating code that might be affected — signal receivers, callbacks, or any
  wiring connected via a local closure (e.g. `AppConfig.ready()`, event hooks).
- **Problem**: Different behaviour locally and on VPS. A `weak=True` (default) signal
  connection to a local closure can be garbage-collected before it ever fires — Django's
  own internal `@lru_cache` signature-validation cache can accidentally mask this locally
  while it fails on the longer-lived VPS process, so manual local/VPS testing alone isn't
  reliable evidence the wiring is correct.
- **Rule**: Check for non-deterministic behaviour — anywhere a receiver/closure is connected
  to a signal or callback with a weak reference, verify explicitly (e.g. force GC, clear
  masking caches) that it survives, or just pass `weak=False` outright, rather than trusting
  that "it worked when I tested it."
- **Applies to**: implement, impl-review

## Never issue a new terminal command while a long-running one may still be executing

- **Context**: Using `run_in_terminal`/`send_to_terminal` for commands whose completion isn't
  instantaneous (test suites, migrations, builds) in a persistent/reused shell.
- **Problem**: `run_in_terminal` reuses one persistent shell across calls. If a new command is
  issued before a prior long-running one (e.g. a ~30-35s test suite) finishes, idle-detection
  can return early ("Command produced no output") while the shell is still busy — the new
  command's keystrokes then just queue up as typeahead instead of running. When the busy
  command finally finishes, the shell drains the queue and runs everything back-to-back, so
  later output snapshots become interleaved/jumbled across calls, sometimes replaying a stale
  leftover run from earlier in the session (e.g. an old "24 tests" result shown next to a real
  "30 tests" run) that looks like a real regression but isn't.
- **Rule**: Run `scripts/verify.sh` (sync) and trust only its `VERDICT:` line / exit code. Do not
  read a still-growing log with `read_file` (it returned stale snapshots, e.g. 8 dots of a
  finished run), and do not add `while`-wait loops, `setsid`/`nohup` launches or "diagnostic"
  commands while the shell is busy — each one queues behind the stuck command. The root cause was
  a 73s suite (PBKDF2 hashing in every `setUp`) outlasting idle-detection; keep the suite fast
  (test runner uses MD5) so no waiting is ever needed. Only if a command is genuinely long, use
  `mode=async` and end the turn until the completion notification arrives.
- **Applies to**: implement, impl-review

## `rc-service status` can lie right after a crash — verify with a real health check

- **Context**: Verifying an OpenRC-managed service (e.g. gunicorn via `supervise-daemon`) after
  `rc-service <name> restart`, especially on the FROG VPS.
- **Problem**: If the new process crashes during boot (e.g. a gunicorn worker fails to boot and
  the master exits), `rc-service <name> status` can still report "started" for a moment —
  stale OpenRC bookkeeping from before the master fully exited — giving false confidence that
  the restart succeeded when the service is actually down.
- **Rule**: After any service restart, confirm liveness with a real functional check (e.g.
  `curl` against `/healthz` or equivalent), not `rc-service status` alone. Treat `rc-service
  status` as a hint, not proof.
- **Applies to**: implement, impl-review

## Clear stale .pyc after a break-check restore before re-running tests

- **Context**: Phases that run the deliberate-break check (edit production code, run tests, `git checkout -- <file>`) and then immediately run the full test suite.
- **Problem**: The break and its restore produced a same-size file with an mtime in the same second as the test run, so Python reused the cached bytecode of the broken version. The full suite went red with exactly the break-check's failures (1 failure, 7 errors) even though the source was already restored and correct.
- **Rule**: After a break-check restore, delete the restored module's `__pycache__/*.pyc` (and its test module's) before the next test run, and treat a red result that exactly matches the break-check's failures as stale bytecode before debugging the code.
- **Applies to**: implement

## Enumerate what a reused framework surface grants beyond the requirement

- **Context**: any change that adopts a framework's built-in UI/admin surface instead of building one
- **Problem**: F-02 reused Django's `UserAdmin` to satisfy FR-001, and that reuse silently also
  granted the admin a password-reset route and a permissions block — powers the PRD forbids.
  Nobody noticed until S-01 was questioned, and the gap was invisible to the one-admin startup
  check because it never changed the privileged-row count.
- **Rule**: When adopting a framework's built-in surface to satisfy a requirement, enumerate what
  it grants beyond the requirement — not just what it satisfies — and narrow it before calling the
  requirement done.
- **Applies to**: frame, research, plan, plan-review, impl-review
