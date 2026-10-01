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
