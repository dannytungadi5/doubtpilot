"""Payee trail: who would actually receive the money.

A bank account number is the one thing a fraudster cannot fake and still get paid, so DoubtPilot remembers
which account belongs to which party and watches for two classic frauds that carry no suspicious words at all:
  1. CHANGED: a known vendor suddenly asks to be paid into a different account (invoice redirection / BEC).
  2. SHARED:  one account serves two different parties, across invoices and claims (ghost vendor, shell provider ring).
It only reads and remembers. It never pays, never contacts anyone. Accounts are shown masked (last 4 digits)."""
import re

# A line is a payment instruction when it carries one of these words. Then the account on that line is the payee.
_PAY_LINE = re.compile(r"\b(?:bank|account|acct|a/c|iban|swift|bic|wire|remit(?:tance)?|transfer|beneficiary|payee|rekening|"
                       r"pay(?:ment)?s?\s+(?:to|into)|deposit|send\s+(?:payment|funds|money))\b", re.I)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ \-]?[A-Z0-9]{2,5}){3,8}\b")
_DIGITS = re.compile(r"(?<![A-Za-z0-9\-/#.,])\d(?:[ \-]?\d){6,30}(?![\d.,]\d)")
_PHONES = re.compile(r"\+\d[\d ()\-]{7,}|\b(?:tel|phone|call|fax|whatsapp|wa|mobile|hp)\b[^\d\n]{0,15}\d[\d ()\-]{6,}", re.I)
_DATES = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b|\b\d{1,2}:\d{2}\b")

def extract(text: str):
    """The first payee account in a message, normalised (no spaces or dashes, upper case), or None.
    Reads any line that talks about paying or banking ("Pay to account:", "wire to", "IBAN", "beneficiary", "bank: ..."),
    with or without a colon, and takes an IBAN or a plain run of 7 or more digits from it."""
    for line in (text or "").splitlines():
        if not _PAY_LINE.search(line):
            continue
        line = _PHONES.sub(" ", _DATES.sub(" ", line))
        for m in _IBAN.finditer(line.upper() if "iban" in line.lower() else line):
            acct = re.sub(r"[\s\-]", "", m.group(0)).upper()
            if sum(c.isdigit() for c in acct) >= 7 and len(acct) >= 15:
                return acct
        m = _DIGITS.search(line)
        if m:
            acct = re.sub(r"[\s\-]", "", m.group(0))
            if len(acct) >= 7:
                return acct
    return None

def mask(acct: str) -> str:
    return "account ending " + acct[-4:] if acct else "no account"

def _norm(party):
    return re.sub(r"[^a-z0-9]", "", (party or "").lower())

def check(led, fields, kind):
    """Returns a list of check dicts (empty when the message names no payee account)."""
    acct = (fields.get("meta") or {}).get("payee")
    if not acct:
        return []
    me = _norm(fields.get("party"))
    out = []
    rows = led.db.execute("SELECT kind,ref,party,meta,status FROM docs").fetchall()
    import json
    known, sharers = set(), set()
    for k, ref, party, meta, status in rows:
        other = (json.loads(meta or "{}")).get("payee")
        if not other:
            continue
        if _norm(party) == me and status in ("filed", "approved", "recorded"):
            known.add(other)
        if other == acct and _norm(party) != me:
            sharers.add(f"{k} '{party}' ({ref})")
    if known and acct not in known:
        out.append({"check": "payee_changed", "verdict": "fail",
                    "reason": f"{fields.get('party')} asks to be paid at {mask(acct)}, but every earlier document from them used "
                              f"{', '.join(sorted(mask(a) for a in known))}. A changed payee with no warning is the classic invoice-redirection fraud"})
    if sharers:
        out.append({"check": "payee_shared", "verdict": "fail",
                    "reason": f"{mask(acct)} is also used by {', '.join(sorted(sharers))}. One account behind two different names is how ghost vendors and shell providers work"})
    if not out:
        out.append({"check": "payee_trail", "verdict": "pass",
                    "reason": f"{mask(acct)} is new for this party and shared with no one else" if not known else f"{mask(acct)} matches this party's history"})
    return out

def table(led):
    """account -> parties, for the `payees` command. Masked."""
    import json
    acc = {}
    for k, ref, party, meta, status in led.db.execute("SELECT kind,ref,party,meta,status FROM docs"):
        a = (json.loads(meta or "{}")).get("payee")
        if a:
            acc.setdefault(a, []).append((k, party, ref, status))
    return acc
