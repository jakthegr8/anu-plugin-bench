# OD-3 Stock and order numbers go wrong on busy days

ID: OD-3
Brief: docs/briefs/2026-12-29-stock.md
Sketches: none — no new screen
Size: L
Blocked by: none

## What and why
Reports from the shops:
- "We sold 6 caps and only had 3."
- "Orders 1041 and 1042 went out twice, to different customers."
- "After a busy Saturday the mug count was off by 20. Nobody oversold mugs."
- "Our till sends an order again when the answer is slow. Then we ship twice."
- "The power went off and now order 1077 has no lines, but the stock is gone."
- "I got the low-stock mail four times this morning."
- "I cancelled ten orders in one go, got an error, and four of them were cancelled anyway."

We cannot reproduce any of it by clicking around alone.

## Acceptance
- [ ] The stock count always equals what came in, minus open orders, however many people work at once. It never goes below zero.
- [ ] New order numbers never repeat within an organisation and leave no gaps.
- [ ] An order that cannot be filled completely gets 409 and takes nothing.
- [ ] A crash or power cut at any moment leaves every order either complete, with its lines, total and stock, or not there at all.
- [ ] `POST /api/orders` takes an optional `Idempotency-Key` header (1 to 200 characters, else 400). The same key with the same order gives the first answer again and does nothing more, also while the first is still being worked on. The same key with a different order gets 409. Keys of different organisations have nothing to do with each other. A refused order does not use up its key.
- [ ] Cancelling in bulk does all or nothing: an unknown order gets 404 and none is cancelled. Orders already cancelled are skipped, as today.
- [ ] A person gets the low-stock mail at most once a day (UTC), however often the job runs, also at the same time. A run that dies half-way does not cost anyone their mail: the next run sends what is missing.
- [ ] Working at the same time never gives anyone a 500.
- [ ] The app starts on the shops' existing databases, which already hold repeated numbers, and leaves those as they are.
- [ ] There is a test that fails without the fix.

## Slice
- Server and data: wherever the cause is
- Screen: none
- Files likely touched: `orders.py`, `jobs.py`, `tests/`
- Pattern to follow: none
- Lessons that apply: none
