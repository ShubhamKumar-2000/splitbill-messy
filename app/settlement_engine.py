from app.currency_utils import as_money, to_cents


def split_cents(amount_cents, participants):
    whole_rupees, paise = divmod(amount_cents, 100)
    base_rupees, extra_rupees = divmod(whole_rupees, len(participants))
    base_paise, extra_paise = divmod(paise, len(participants))
    shares = []
    for index in range(len(participants)):
        cents = base_rupees * 100 + base_paise
        if index < extra_rupees:
            cents += 100
        if index < extra_paise:
            cents += 1
        shares.append(cents)
    return shares


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = to_cents(expense["amount"])
        participants = expense["participants"] or list(members)
        shares = split_cents(amount, participants)
        balances[expense["payer"]] += amount
        for person, share in zip(participants, shares):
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
        transfers.append({"from": debtor, "to": creditor, "amount": as_money(paid)})
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
