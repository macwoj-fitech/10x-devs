---
starter_id: django
package_manager: uv
project_name: 10x-money-allocation
hints:
  language_family: python
  team_size: solo
  deployment_target: self-host
  ci_provider: github-actions
  ci_default_flow: auto-deploy-on-merge
  bootstrapper_confidence: verified
  path_taken: standard
  quality_override: false
  self_check_answers: null
  has_auth: true
  has_payments: false
  has_realtime: false
  has_ai: false
  has_background_jobs: false
---

## Why this stack

A solo saver-ledger MVP with a hard three-week after-hours budget can afford almost
no infrastructure work, and nearly every requirement in the PRD maps onto something
Django already ships: username/password sign-in, password change, admin-created
accounts, per-user data isolation, integer-money models, migrations, and an
append-only transaction table. Django is the recommended default for a Python web
app and its scaffolding confidence is verified, so bootstrapping should be smooth.
Deployment is self-hosted on a small Mikr.us VPS, which suits the expected load
(a few dozen users, low traffic, small data) and avoids a platform bill; CI runs on
GitHub Actions with auto-deploy on merge to main. The one known gap is that plain
Django is not type-annotated, so an agent reasons less reliably from source alone —
compensated by a project convention of type hints everywhere, explicit schema
validation at form/API boundaries, and mypy in CI, recorded in the project's
instruction file. FastAPI was the alternative considered and rejected: it would have
meant hand-building auth, ORM, and migrations this timeline cannot absorb.
