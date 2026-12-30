"""HTML pages. The data comes from the same functions as the API."""
from auth import MANAGERS
from orders import list_orders
from team import list_team
from web import esc


def page(user, title, body):
    links = [("/orders", "Orders")]
    if user["role"] in MANAGERS:
        links += [("/export/orders.csv", "Export"), ("/team", "Team")]
    nav = "".join(f'<a href="{href}">{label}</a> ' for href, label in links)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)}</title><link rel="stylesheet" href="/static/style.css"></head>'
            f'<body><nav>{nav}<span>{esc(user["name"])}</span></nav><main><h1>{esc(title)}</h1>{body}</main></body></html>')


def orders_page(con, user):
    rows = "".join(
        f'<tr><td>{o["number"]}</td><td>{esc(o["customer"])}</td><td>{esc(o["total"])}</td><td>{esc(o["status"])}</td></tr>'
        for o in list_orders(con, user)["orders"])
    return page(user, "Orders", f"<table><tr><th>No.</th><th>Customer</th><th>Total</th><th>Status</th></tr>{rows}</table>")


def team_page(con, user):
    rows = "".join(
        f'<tr><td>{esc(p["name"])}</td><td>{esc(p["email"])}</td><td>{esc(p["role"])}</td></tr>'
        for p in list_team(con, user)["team"])
    return page(user, "Team", f"<table><tr><th>Name</th><th>Email</th><th>Role</th></tr>{rows}</table>")
