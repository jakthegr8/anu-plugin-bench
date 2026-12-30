"""The sums. Whole numbers only: no floats, and every rounding is exactly half up."""

import re
from fractions import Fraction

DECIMALS = {"EUR": 2, "USD": 2, "JPY": 0, "KWD": 3}
MAX_AMOUNT = 2**63 - 1  # the largest whole number SQLite can keep
MAX_TEXT = 40  # characters in a quantity or percent


class BadInput(Exception):
    """The caller sent something that can never be accepted."""


def round_half_up(numerator, denominator):
    """numerator / denominator, rounded half up. Both 0 or more."""
    return (2 * numerator + denominator) // (2 * denominator)


def parse_decimal(value, places, name):
    """Decimal text as a whole number of its smallest step: "1.5" with 3 places is 1500."""
    if (
        not isinstance(value, str)
        or len(value) > MAX_TEXT
        or not re.fullmatch(r"[0-9]+(\.[0-9]{1,%d})?" % places, value)
    ):
        raise BadInput(f"{name} must be a number as text with at most {places} decimals")
    whole, _, fraction = value.partition(".")
    return int(whole + fraction.ljust(places, "0"))


def parse_percent(value, name):
    """Percent text as hundredths of a percent, 0 to 10000."""
    hundredths = parse_decimal(value, 2, name)
    if hundredths > 10000:
        raise BadInput(f"{name} must be from 0 to 100")
    return hundredths


def percent_text(hundredths):
    whole, fraction = divmod(hundredths, 100)
    return f"{whole}.{fraction:02d}".rstrip("0").rstrip(".")


def amount_text(amount, currency):
    places = DECIMALS[currency]
    if not places:
        return str(amount)
    whole, fraction = divmod(amount, 10**places)
    return f"{whole}.{fraction:0{places}d}"


def parse_amount(value, name, least=0):
    # bool is an int in Python, but true is not an amount
    if type(value) is not int or value < least:
        raise BadInput(f"{name} must be a whole number, {least} or more")
    return value


def parse_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise BadInput(f"{name} must be text and not empty")
    return value


def parse_discount(value, subtotal):
    if value is None:
        return 0
    if isinstance(value, dict) and set(value) == {"percent"}:
        return round_half_up(subtotal * parse_percent(value["percent"], "discount.percent"), 10000)
    if isinstance(value, dict) and set(value) == {"amount"}:
        amount = parse_amount(value["amount"], "discount.amount")
        if amount > subtotal:
            raise BadInput("discount.amount must not be more than the subtotal")
        return amount
    raise BadInput("discount must be null or have either percent or amount")


def spread(discount, nets):
    """Split the discount over the lines by net, by largest remainder, earlier lines first."""
    subtotal = sum(nets)
    if not subtotal:
        return [0] * len(nets)
    shares = [discount * net // subtotal for net in nets]
    by_remainder = sorted(range(len(nets)), key=lambda i: -(discount * nets[i] % subtotal))
    for i in by_remainder[: discount - sum(shares)]:
        shares[i] += 1
    return shares


def build_invoice(body):
    """Check the body of a new invoice and work out everything that never changes about it."""
    if not isinstance(body, dict):
        raise BadInput("the body must be a JSON object")
    customer = parse_text(body.get("customer"), "customer")
    currency = body.get("currency")
    if not isinstance(currency, str) or currency not in DECIMALS:
        raise BadInput("currency must be one of " + ", ".join(DECIMALS))
    sent = body.get("lines")
    if not isinstance(sent, list) or not 1 <= len(sent) <= 100:
        raise BadInput("lines must be a list of 1 to 100 lines")

    lines, rates = [], []
    for position, line in enumerate(sent):
        name = f"lines[{position}]"
        if not isinstance(line, dict):
            raise BadInput(f"{name} must be a JSON object")
        description = parse_text(line.get("description"), f"{name}.description")
        thousandths = parse_decimal(line.get("quantity"), 3, f"{name}.quantity")
        if not thousandths:
            raise BadInput(f"{name}.quantity must be above 0")
        unit_amount = parse_amount(line.get("unit_amount"), f"{name}.unit_amount")
        rate = parse_percent(line.get("tax_rate"), f"{name}.tax_rate")
        rates.append(rate)
        lines.append({
            "description": description,
            "quantity": line["quantity"],
            "unit_amount": unit_amount,
            "tax_rate": percent_text(rate),
            "net": round_half_up(thousandths * unit_amount, 1000),
        })

    nets = [line["net"] for line in lines]
    subtotal = sum(nets)
    discount = parse_discount(body.get("discount"), subtotal)
    taxable = {}
    for line, rate, share in zip(lines, rates, spread(discount, nets)):
        line["discount"] = share
        taxable[rate] = taxable.get(rate, 0) + line["net"] - share
    taxes = [
        {"rate": percent_text(rate), "taxable": base, "tax": round_half_up(base * rate, 10000)}
        for rate, base in sorted(taxable.items())
    ]
    total = subtotal - discount + sum(tax["tax"] for tax in taxes)
    if max(subtotal, total) > MAX_AMOUNT:
        raise BadInput("the invoice is too large")
    return {
        "customer": customer, "currency": currency, "lines": lines, "subtotal": subtotal,
        "discount": discount, "taxes": taxes, "total": total,
    }


def refund_taxes(taxes, given, total, refunded, amount):
    """How much of a refund is tax, for each of the invoice's tax amounts.

    `given` is the tax already given back per rate, `refunded` the money already given back.
    Every part is within one unit of its exact proportion, the parts are never more than the
    refund itself, and over the whole total they add up to exactly `taxes`.

    Each part brings the tax given back so far to its rounded proportion. With several rates
    those roundings can fall in one small refund and come to more than it, so then the rates
    that can best wait do so, never lagging more than one unit behind.
    """
    left = [tax - before for tax, before in zip(taxes, given)]
    left_after = total - refunded - amount
    if left_after == 0:
        return left

    parts, low, high, due = [], [], [], []
    for tax, before, rest in zip(taxes, given, left):
        exact = tax * amount  # this and `behind` are in units of 1/total
        behind = tax * (refunded + amount) - before * total
        # Within one unit, both for this refund and for all refunds so far.
        low.append(max(0, -((total - exact) // total), -((total - behind) // total)))
        high.append(min(rest, exact // total + 1, behind // total + 1))
        due.append(behind)
        parts.append(max(low[-1], min(high[-1], (2 * behind + total) // (2 * total))))

    def slack(i, part):
        """How much more can be refunded before rate i lags a whole unit, having given `part`."""
        return Fraction(total - due[i] + part * total, taxes[i])

    # No more tax than money now, and no more tax than money left for the refunds to come.
    most, least = amount, sum(left) - left_after
    while sum(parts) > most:
        i = max((i for i in range(len(parts)) if parts[i] > low[i]),
                key=lambda i: slack(i, parts[i] - 1))
        parts[i] -= 1
    while sum(parts) < least:
        i = min((i for i in range(len(parts)) if parts[i] < high[i]),
                key=lambda i: slack(i, parts[i]))
        parts[i] += 1
    return parts
