"""Reconciliation: match filed invoices with card charges, and notice when one bill was paid twice.

Reads the ledger only. It never pays, refunds or disputes anything; it reports.
"""
import re

def _norm(s):
    s = (s or "").lower()
    s = re.sub(r"\.(example|test|invalid|com|org|net)\b.*", "", s)
    return re.sub(r"[^a-z0-9]", "", s)

def _same_party(a, b):
    na, nb = _norm(a), _norm(b)
    return len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na)

def find(led):
    """Returns (matches, doubles). A match is an invoice that a card charge of the same amount from the same
    party appears to have paid. A double is an invoice with two or more such charges."""
    inv = led.db.execute("SELECT ref,party,amount,currency FROM docs WHERE kind='invoice' AND status IN ('filed','approved')").fetchall()
    cards = led.db.execute("SELECT ref,party,amount,currency,doc_date FROM docs WHERE kind='card' AND status IN ('recorded','flagged','approved')").fetchall()
    matches, doubles = [], []
    for i in inv:
        hits = [c for c in cards if c[2] is not None and i[2] is not None and abs(c[2] - i[2]) < 0.005
                and (c[3] or "USD") == (i[3] or "USD") and _same_party(i[1], c[1])]
        if hits:
            matches.append({"invoice": i[0], "party": i[1], "amount": i[2], "charges": [h[0] for h in hits],
                            "why": f"invoice {i[0]} ({i[1]}, {i[2]:.2f}) looks paid by card charge at {hits[0][1]} on {(hits[0][4] or '')[:10]}"})
        if len(hits) > 1:
            doubles.append({"invoice": i[0], "party": i[1], "amount": i[2], "charges": [h[0] for h in hits],
                            "why": f"invoice {i[0]} ({i[1]}, {i[2]:.2f}) matches {len(hits)} card charges: it may have been paid twice. Check with your bank or the vendor"})
    return matches, doubles
