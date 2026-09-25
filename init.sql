-- Runs once, on first initialisation of an empty data volume.
--
-- Two jobs, both in service of "local must not be more permissive than production":
--
-- 1. The mariadb image grants the app user ALL PRIVILEGES on its own database. FROG grants a
--    narrower, specific list (verified 2026-09-25). ALL includes TRIGGER, EVENT, CREATE ROUTINE,
--    EXECUTE and CREATE VIEW — none of which production has, so code using them would pass
--    locally and fail on deploy. Narrow it to FROG's exact set.
--
-- 2. Django's test runner creates and drops `test_db_f3541` (plus `test_db_f3541_N` under
--    --parallel). Production deliberately cannot create databases, but tests must, so the same
--    privilege set is extended over the `test_` namespace only. `\_` escapes the SQL wildcard.

REVOKE ALL PRIVILEGES ON `db\_f3541`.* FROM 'f3541'@'%';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, REFERENCES, INDEX, ALTER,
      CREATE TEMPORARY TABLES, LOCK TABLES
  ON `db\_f3541`.* TO 'f3541'@'%';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, REFERENCES, INDEX, ALTER,
      CREATE TEMPORARY TABLES, LOCK TABLES
  ON `test\_%`.* TO 'f3541'@'%';

FLUSH PRIVILEGES;
