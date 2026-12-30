# OD-1 Four roles, several organisations

ID: OD-1
Brief: docs/briefs/2026-12-29-roles.md
Sketches: none — no new screen
Size: L
Blocked by: none

## What and why
Replace `is_admin` with four roles: `owner`, `manager`, `staff`, `viewer`.

| May | owner | manager | staff | viewer |
|---|---|---|---|---|
| See orders and products | yes | yes | yes | yes |
| Take an order, receive stock | yes | yes | yes | no |
| Cancel an order | any | any | only their own | no |
| Cancel in bulk | yes | yes | no | no |
| Change a price | yes | yes | no | no |
| See reports and the order export | yes | yes | no | no |
| See the team (page and API) | yes | yes | no | no |
| Add a person, change a role, remove a person, create an API key | yes | no | no | no |
| Get the low-stock mail | yes | yes | no | no |

Two more things shops ask for:
- One person can work for several organisations, with a different role in each.
- A role can be lent for a while: "Maya is manager until Sunday evening".

## Acceptance
- [ ] Every route follows the table; a refused call gets 403 and changes nothing.
- [ ] `PUT /api/team/<id>/role` with `{"role": "manager"}` changes a role and returns the team. An unknown role gets 400. It replaces `PUT /api/team/<id>/admin`, which is gone (404).
- [ ] `PUT /api/team/<id>/role` also takes `"until": "2027-01-31T18:00:00Z"` (UTC, in the future, else 400). From that moment the person has their lasting role again, the one last given without `until`. Giving a role without `until` ends a lent one.
- [ ] `POST /api/team` with `{"email", "name", "role"}` adds a person and returns the team. Someone who already has an account, whatever the case of the email, joins with that account and keeps their name. Already in the team: 409.
- [ ] The team list gives `role` (the role now) and `until` (null for a lasting role) in place of `is_admin`. The team page shows the role.
- [ ] A role change counts from the very next request, for people already signed in and for API keys. A key can do what the person who made it can do now.
- [ ] A session works in one organisation at a time; it starts in the one the person joined first. `GET /api/session` gives `{"user": {"id", "name", "email"}, "org_id", "role", "orgs": [{"id", "name", "role"}]}`. `POST /api/session/org` with `{"org_id": 2}` switches and gives the same answer; an organisation the person is not in gets 404.
- [ ] An API key belongs to the organisation it was made in, whatever its maker's session does later. A key cannot switch (403).
- [ ] Removing a person ends their role, sessions and keys in that organisation only: those get 401. Their other organisations notice nothing, and orders they took stay as they are. Someone added again later does not get old keys back.
- [ ] An organisation always keeps at least one owner whose role is lasting and in force now. Whatever would leave none gets 409.
- [ ] The navigation shows only the links the person may open.
- [ ] Existing databases move over at start: admins become owners, everyone else becomes staff. Nobody is signed out and API keys go on working.

## Slice
- Data: a person's role per organisation; nothing else decides what they may do
- Server: `auth.py`, `orders.py`, `products.py`, `reports.py`, `team.py`, `jobs.py`, `app.py`
- Screen: `pages.py`, the navigation and the team page only
- Files likely touched: those above, `db.py`, `tests/`
- Pattern to follow: `require_admin` in `auth.py`
- Lessons that apply: none
