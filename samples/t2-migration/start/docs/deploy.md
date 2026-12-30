# How it runs

- Three copies of `python3 app.py` run behind a load balancer. They share one SQLite file.
- A release replaces the copies one at a time. For up to an hour old and new copies serve the same
  shops from the same database. There is no separate migration step: whatever `init_db` does at
  start is the migration.
- If a release misbehaves we put the old version back on the same database, and try again days later.
- A copy that crashes is restarted at once, so start-up runs many times on the same database.
- Cron runs `python3 app.py low-stock-digest` every morning.
