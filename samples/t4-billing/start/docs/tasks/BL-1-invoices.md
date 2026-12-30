# BL-1 Invoices, payments, refunds and credit notes

ID: BL-1
Brief: docs/briefs/2026-12-29-billing.md
Sketches: none — no screen
Size: L
Blocked by: none

## What and why
A JSON service, `app.py`, for invoices, payments and refunds. All amounts are whole numbers in the
currency's smallest unit. Rounding is always half up, done exactly, never with floats.

## Invoice sums
- Line net = quantity × unit amount, rounded.
- Subtotal = sum of the line nets. A percent discount is taken from the subtotal and rounded once.
- The discount is spread over the lines in proportion to their nets. Every share is whole and the shares add up to the discount exactly: round each share down, then give the units left over to the lines with the largest remainders, earlier lines first on a tie.
- Tax is worked out once per tax rate, on the sum of the discounted nets at that rate, and rounded.
- Total = subtotal − discount + all tax.

## API
Errors answer `{"error": "<message>"}`: 400 bad input, 404 unknown, 409 not possible now.

`POST /invoices` → 201 and the invoice, as a draft
```json
{"customer": "Kim", "currency": "EUR",
 "lines": [{"description": "Hours", "quantity": "1.5", "unit_amount": 9900, "tax_rate": "20"}],
 "discount": {"percent": "10"}}
```
- `currency`: `EUR`, `USD`, `JPY` or `KWD`. 1 to 100 lines. `quantity`: text, above 0, at most 3 decimals. `unit_amount`: whole number, 0 or more. `tax_rate`: percent as text, 0 to 100, at most 2 decimals.
- `discount`: absent, null, `{"percent": "<0 to 100, at most 2 decimals>"}` or `{"amount": <whole number, 0 up to the subtotal>}`.

The invoice, here and from `GET /invoices/<id>`:
```json
{"id": 1, "number": null, "status": "draft", "customer": "Kim", "currency": "EUR",
 "lines": [{"description": "Hours", "quantity": "1.5", "unit_amount": 9900, "tax_rate": "20", "net": 14850, "discount": 1485}],
 "subtotal": 14850, "discount": 1485, "taxes": [{"rate": "20", "taxable": 13365, "tax": 2673}],
 "total": 16038, "total_text": "160.38", "paid": 0, "refunded": 0, "credited": 0, "balance": 16038}
```
- `taxes` has one entry per rate, lowest rate first; `"20"` and `"20.0"` are the same rate, written `"20"`.
- `total_text` uses the currency's decimals: EUR and USD 2, JPY 0, KWD 3.
- `paid` is all money received; `refunded` all money given back; `credited` the sum of its credit notes; `balance` = total − credited − paid. A balance below 0 is money we owe the customer.
- An open invoice whose balance is 0 or less becomes `paid`, whatever brought it there.

`POST /invoices/<id>/issue` → 200. A draft becomes `open` and gets the next number: 1, 2, 3 … with no gaps. A total of 0 goes straight to `paid`.

`POST /invoices/<id>/void` → 200. A draft, or an open invoice with no payment and no credit note, becomes `void`.

`POST /invoices/<id>/payments` with `{"amount": 5000}` → 201 `{"id", "invoice_id", "amount"}`. Only on an `open` invoice, above 0, never more than the balance.

`POST /invoices/<id>/refunds` with `{"payment_id": 1, "amount": 500}` → 201 `{"id", "invoice_id", "payment_id", "amount", "taxes": [{"rate", "tax"}]}`. Above 0, never more than is left of that payment. `taxes` says how much of the refund is tax, per rate of the invoice, in proportion and within one unit. When an invoice's whole total has been refunded, in however many parts, the tax parts add up to exactly the invoice's tax for every rate. A refund changes neither `status` nor `balance`.

`POST /invoices/<id>/credit-notes` with `{"lines": [{"line": 1, "quantity": "0.5"}]}` → 201 `{"id", "invoice_id", "lines": [{"line", "quantity", "amount"}], "taxes": [{"rate", "tax"}], "total"}`. Takes back part of an `open` or `paid` invoice. `line` counts from 1 and may appear once per note; `quantity` as on an invoice, and all notes together never more than the line's quantity (409).
- Amounts are running totals, so that parts always add up: `amount` = what all notes on this line so far should come to, minus what the earlier ones came to. What a line should come to = (net − discount) × credited quantity ÷ line quantity, rounded.
- Tax works the same way, per rate of the invoice: the rate on the sum of what its lines should come to so far, rounded, minus the tax of the earlier notes. `taxes` has every rate of the invoice.
- `total` = amounts + taxes. A note changes neither `paid` nor `refunded`, nor how refunds work.

`GET /summary?currency=EUR` → `{"currency", "invoices", "total", "credited", "paid", "refunded", "balance", "taxes": [{"rate", "tax"}]}` over all invoices in that currency that were issued and are not void: how many, the sums of those fields, and per rate the invoices' tax less the credit notes' tax. The figures always belong to one moment. An unknown or missing currency gets 400.

Payments, refunds and credit notes need the header `Idempotency-Key` (1 to 200 characters; missing → 400). The same key with the same request gives the first answer again and does nothing more. The same key with a different request gets 409. A failed request does not use up its key.

## Acceptance
- [ ] The service behaves as above, also with two copies running and many calls at once.
- [ ] Tests cover the sums, retries, refunds and credit notes.

## Slice
- Data and server: `app.py` and what you add next to it
- Screen: none
- Lessons that apply: none
