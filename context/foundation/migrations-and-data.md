# Migrations and data safety

**DATA STATUS: DISPOSABLE (mock data, locally and on the VPS).**
Change this line to `REAL — never delete, squash or rewrite applied migrations` the day real data exists,
and do the checklist in section 3 on that same day.

## 1. How it behaves now

- Every push to `main` runs CI and then [scripts/vps_deploy.sh](../../scripts/vps_deploy.sh), which runs
  `manage.py migrate` on the VPS. There is no confirmation step and **no backup** (FROG keeps none).
- [0006_reset_ledger_data.py](../../ledger/migrations/0006_reset_ledger_data.py) deletes every transaction, every
  goal and every non-staff user. Only the admin stays. It is on this branch only; `main` ends at `0005`.
  - **The first deploy of this branch to the VPS runs it and wipes all saver data there.**
  - Locally it has already run on your database, so it will not run again. A fresh database runs it on empty tables.
- [0008](../../ledger/migrations/0008_delete_unplaced_entries.py) deletes transactions with no place (nothing is
  left after 0006). [0009](../../ledger/migrations/0009_require_place_and_time.py) and
  [0010](../../ledger/migrations/0010_place_status_events.py) only backfill; they delete nothing.
- No other migration deletes data. In-app saver deletion by the admin is a separate, deliberate feature.
- The admin account is rebuilt from `DJANGO_ADMIN_USERNAME` / `DJANGO_ADMIN_PASSWORD` by the `post_migrate` sync
  in [apps.py](../../ledger/apps.py), so an emptied database gets its admin back on the next `migrate`.

## 2. While data is disposable: the planned reset

Do this once, before merging `user-defined-refactoring` (the schema has settled by then). Decision recorded in
`context/changes/add-place-and-time-where-money-is-deposited/reviews/impl-review.md`, F4. Tracked as item 4 and rows
6.6–6.9 of Phase 6 in `context/changes/user-defined-refactoring/plan.md`.

1. Delete `ledger/migrations/0001`–`0011` and run `makemigrations` to get one migration with no data steps. Name it
   something other than `0001_initial` (e.g. `0001_ledger_schema`). On a VPS that was not wiped, `migrate` then fails
   with "table already exists" instead of silently skipping it. Verify that once on a copy before relying on it.
2. Local: `docker compose down -v`, then `docker compose up -d` and `migrate`.
3. VPS, **before** merging to `main`: drop all of this app's tables, including `django_migrations`. Only this
   app's tables: the server is shared and has no backups. Then merge; the deploy's `migrate` builds the schema and
   recreates the admin.
4. Run `scripts/verify.sh`, and check that no `RunPython` delete remains:
   `grep -rn "\.delete()\|DeleteModel\|RemoveField\|RunSQL" ledger/migrations`.

## 3. The day data becomes real

1. Flip the DATA STATUS line above, and add the same line near the top of `AGENTS.md`.
2. From now on migrations only append. Never delete, squash, regenerate or rename an applied migration.
3. A migration that needs existing rows to change must migrate them (e.g. assign a default value or row), never
   delete them. Destructive operations (`.delete()`, `DeleteModel`, `RemoveField`, `RunSQL`, a column becoming NOT NULL
   without a default or backfill) need an explicit decision and a backup first.

## 4. Before every deploy that contains a migration (after the switch)

1. Preview what will run: locally `scripts/check.sh`, then
   `set -a; . ./.env; set +a; uv run python manage.py migrate --plan`, and `sqlmigrate <app> <name>` for the SQL.
2. Back up the VPS database first. Template (unverified on the VPS; check that `mysqldump` is installed there):
   `set -a; . /etc/money-allocation.env; set +a; mysqldump -h "$DJANGO_DB_HOST" -u "$DJANGO_DB_USER" -p"$DJANGO_DB_PASSWORD" "$DJANGO_DB_NAME" > /root/backup-$(date +%F-%H%M).sql`
   Keep a copy off the server.
3. Rehearse: load that dump into the local `docker compose` MariaDB (10.5) and run `migrate` there.
4. Merge only if the rehearsal keeps every row. Never cancel a running Deploy; DDL is not transactional (see
   [the runbook](../changes/deployment/local-to-vps-deploy-instruction.md)).
5. Rolling back code does not undo a migration. Restore from the dump if a migration lost data.
