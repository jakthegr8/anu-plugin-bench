# OD-2 Customers and exact totals

ID: OD-2
Brief: docs/briefs/2026-12-29-customers.md
Sketches: none — no new screen
Size: L
Blocked by: none

## What and why
Move `orders.customer` (typed text) into a `customers` table and `orders.total` (text) into whole
cents. A sample of real old rows is in `docs/legacy-sample.csv`.

## Data
- `customers`: `id`, `org_id`, `name`, `email` (null when unknown)
- `orders.customer_id` → `customers.id`; `orders.total_cents` INTEGER
- `migration_issues`: `id`, `order_id`, `field` (`customer` or `total`), `value` (the exact old text), `reason`
- The old columns `orders.customer` and `orders.total` stay, unchanged, for existing rows.

## Rules for the old data
Customer text:
- `Name <email>`, a bare `email`, or a bare `Name`. Ignore spaces around and repeated spaces inside.
- Same organisation and same email, ignoring upper and lower case: one customer. The name is the first non-empty one, by order id. With no name at all, `name` is the email.
- No email: same organisation and same name, ignoring case: one customer. Never join a customer without an email to one with an email.
- Never share a customer between organisations.
- Empty text: `customer_id` stays null and an issue is recorded.

Totals:
- Readable: an optional `$`, digits with or without commas between thousands, and an optional point with one or two digits. `1,234.5` is 123450 cents. Spaces around it are fine.
- Anything else, such as `12,50`, `n/a` or `-5.00`, is not guessed: `total_cents` stays null and an issue is recorded.

## Acceptance
- [ ] After start, every old order follows the rules above.
- [ ] Starting again, or starting several copies at once, changes nothing and adds no second customer or issue. A start that dies half-way leaves nothing half-done.
- [ ] The release goes out as `docs/deploy.md` says. While old and new copies run side by side both keep working, and new copies show the orders that old copies take, everywhere, by the same rules as any other order. The same holds after going back to the old version and forward again.
- [ ] `GET /api/customers` gives `{"customers": [{"id", "name", "email", "orders", "spent"}]}` for the caller's organisation, by name: the number of open orders and their readable totals added up exactly, as text such as `1234.50`. Everyone who is signed in may see it.
- [ ] New orders fill `customer_id` and `total_cents` by the same rules, and find an existing customer instead of adding a second one.
- [ ] Every answer from the API, the export and the pages is the same as before for the same data, down to the text of `customer` and `total`. Two exceptions: monthly sales are added in exact cents and leave out totals that cannot be read (the order still counts), and top customers are counted per customer and show the customer's name.

## Slice
- Data and server: `db.py`, `orders.py`, `reports.py`
- Screen: none
- Files likely touched: those above, `tests/`
- Pattern to follow: `init_db` in `db.py`
- Lessons that apply: none
