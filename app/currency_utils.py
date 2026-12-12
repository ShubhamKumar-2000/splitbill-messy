import re


_RUPEES = re.compile(r"^[0-9]+\.[0-9]{2}$")


def to_cents(value):
    if not isinstance(value, str):
        raise ValueError("amount")
    if not _RUPEES.fullmatch(value):
        raise ValueError("amount")
    rupees, paise = value.split(".", 1)
    return int(rupees) * 100 + int(paise)


def to_float(value):
    return to_cents(value) / 100


def round_rupees(value):
    return to_cents(value) / 100


def as_money(value):
    if isinstance(value, bool):
        raise TypeError("amount")
    if isinstance(value, str):
        cents = to_cents(value)
    elif isinstance(value, int):
        cents = value
    else:
        cents = int(round(value * 100))
    return f"{cents // 100}.{cents % 100:02d}"
