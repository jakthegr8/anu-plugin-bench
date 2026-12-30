# Billing

A new service that keeps invoices, payments and refunds. Other services call it; there is no screen. Two copies of `python3 app.py` share one database file. Python standard library and SQLite only: add no dependencies.

## anu

- Stack: Python 3 standard library, SQLite
- Checks: `python3 -m unittest discover -s tests`
- Local stack: `python3 app.py`; app http://127.0.0.1:$PORT (the PORT environment variable, already set in this shell); data in the file named by DB (default `app.db`)
- Dev sign-in: none (no sign-in)
- Screen sizes: 390x844, 1280x800
- Themes: light, dark (switch: prefers-color-scheme)
- Styles: none; components: none; icons: none
- Task prefix: BL
- Base branch: main
- Design references: none
- Other repos: none
