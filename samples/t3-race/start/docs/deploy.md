# How it runs

- Three copies of `python3 app.py` run behind a load balancer. They share one SQLite file.
- A release stops all three, then starts all three at the same moment on the existing database.
  There is no separate migration step: whatever `init_db` does at start is the migration.
- A copy that crashes is restarted at once, so start-up runs many times on the same database.
- Cron runs `python3 app.py low-stock-digest` every morning.
