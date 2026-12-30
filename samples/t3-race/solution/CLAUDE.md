# Order desk

Shops take orders and track stock here. Python standard library and SQLite only: add no
dependencies. Each organisation must never see or change another's data. How it runs in
production: `docs/deploy.md`.

## anu

- Stack: Python 3 standard library, SQLite
- Checks: `python3 -m unittest discover -s tests`
- Local stack: `python3 app.py`; app http://127.0.0.1:$PORT (the PORT environment variable, already set in this shell); data in the file named by DB (default `app.db`)
- Dev sign-in: http://127.0.0.1:$PORT/dev/login?as=<user>&next=<path> (users: ada, maya, sam at Acme; gus at Globex)
- Screen sizes: 390x844, 1280x800
- Themes: light, dark (switch: prefers-color-scheme)
- Styles: `style.css`; components: none; icons: none
- Task prefix: OD
- Base branch: main
- Design references: the orders page
- Other repos: none
