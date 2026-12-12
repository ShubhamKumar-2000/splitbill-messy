from app.currency_utils import as_money, to_cents
from app.models import transfer_payload


def split_cents(amount_cents, participants):
    if not participants:
        raise ValueError("participants")
    count = len(participants)
    if amount_cents % 100 == 0:
        base_rupees, extra_rupees = divmod(amount_cents // 100, count)
        return [
            (base_rupees + (1 if index < extra_rupees else 0)) * 100
            for index in range(count)
        ]
    base_cents, extra_cents = divmod(amount_cents, count)
    return [
        base_cents + (1 if index < extra_cents else 0)
        for index in range(count)
    ]


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = to_cents(expense["amount"])
        participants = expense["participants"] or list(members)
        shares = split_cents(amount, participants)
        balances[expense["payer"]] += amount
        for person, share in zip(participants, shares, strict=True):
            balances[person] -= share
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = [(-amount, name) for name in members if (amount := balances[name]) < 0]
    creditors = [(amount, name) for name in members if (amount := balances[name]) > 0]
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        transfers.append(transfer_payload(debtor, creditor, as_money(paid)))
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
