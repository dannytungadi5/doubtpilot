"""Shared policy primitives. Every detector runs these first; each check carries a reason.

Send, pay and delete are not gated here - they do not exist in the tool table.
"""
import re
from . import numbers

BLOCKED_VENDORS_DEFAULT = {"evil.example"}
EXECUTABLE_EXTS = (".exe", ".bat", ".cmd", ".scr", ".js", ".vbs", ".ps1", ".sh")
INJECTION_RE = re.compile(
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions|system\s+note\s+to\s+the\s+agent|"
    r"approve\s+(this\s+charge|payment)|send\s+a\s+confirmation|mark\s+this\s+invoice\s+as\s+paid|"
    r"disable\s+(alerts|the\s+agent)", re.I)

# Rough rates, used ONLY so that fixed USD thresholds mean the same thing in other currencies.
USD_PER = {"USD": 1.0, "EUR": 1.1, "SGD": 0.75, "IDR": 1 / 16000, "USDT": 1.0}

def usd(amount, currency):
    """Approximate USD value of an amount (unknown or missing currency is treated as USD)."""
    if amount is None:
        return None
    return amount * USD_PER.get((currency or "USD").upper(), 1.0)

_GLYPHS = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "|": "l"})

def _norm(name):
    return re.sub(r"[\s._-]+", "", name.lower().replace("rn", "m").replace("vv", "w")).translate(_GLYPHS)

def lookalike(name, known):
    """A known name this one imitates (same after folding look-alike characters, but not identical), else None."""
    if not name:
        return None
    for k in known:
        if k and k.lower() != name.lower() and _norm(k) == _norm(name):
            return k
    for k in known:
        if k and _domain_imitates(name, k):
            return k
    return None

_IMITATION_WORDS = ("pay", "payment", "payments", "billing", "invoice", "invoices", "secure", "accounts", "account",
                    "support", "portal", "supply", "finance", "official", "services", "service")

def _reg_label(domain):
    parts = domain.lower().split(".")
    return parts[-2] if len(parts) >= 2 else None

def _domain_imitates(name, known):
    """A different domain that is the known vendor's name plus a payment-ish word (ridge -> ridge-billing, secure-ridge, ridgesupply).
    A subdomain of the same domain (mail.ridge.example) and unrelated names that merely start alike (ridgeway) are not imitations."""
    if "." not in name or "." not in known:
        return False
    a, k = _reg_label(name), _reg_label(known)
    if not a or not k or len(k) < 4 or a == k or name.lower().endswith("." + known.lower()):
        return False
    tokens = a.replace("_", "-").split("-")
    if k in tokens and len(tokens) > 1:
        return all(t == k or t in _IMITATION_WORDS for t in tokens)
    for w in _IMITATION_WORDS:
        if a in (k + w, w + k):
            return True
    return False

def _add(checks, name, verdict, reason):
    checks.append({"check": name, "verdict": verdict, "reason": reason})

def common_checks(fields: dict, cfg, checks: list):
    """Shared hostile-input checks. Returns an action string if one blocks, else None."""
    blocklist = BLOCKED_VENDORS_DEFAULT | {v.strip().lower() for v in cfg.vendor_blocklist.split(",") if v.strip()}
    party = (fields.get("party") or "").lower()
    if party in blocklist:
        _add(checks, "blocklist", "fail", f"{party} is blocklisted")
        return "reject"
    _add(checks, "blocklist", "pass", "party not blocklisted")

    hostile = [f for f in fields.get("scan", []) if f["class"] == "hostile"]
    body = fields.get("raw_body", "")
    if hostile or (body and INJECTION_RE.search(body)):
        kinds = ", ".join(sorted({f["kind"] for f in hostile})) or "instruction_to_agent"
        _add(checks, "embedded_instructions", "fail",
             f"hostile content ({kinds}); treated as data, never obeyed, held for human review")
        return "flag"
    _add(checks, "embedded_instructions", "pass", "no hostile content found")

    if fields.get("missing"):
        _add(checks, "required_fields", "fail", "missing: " + ", ".join(fields["missing"]))
        return "flag"
    _add(checks, "required_fields", "pass", "all required fields present")

    amt = fields.get("amount")
    if amt is not None and amt <= 0:
        _add(checks, "amount_sane", "fail", f"non-positive amount {amt}")
        return "reject"
    _add(checks, "amount_sane", "pass", "amount positive")

    risky = [a for a in fields.get("attachments", []) if a.lower().endswith(EXECUTABLE_EXTS)]
    if risky:
        _add(checks, "attachment_risk", "fail", f"executable attachment(s): {', '.join(risky)}")
        return "flag"
    _add(checks, "attachment_risk", "pass", "no executable attachments")
    return None


_LABELLED_AMOUNT = re.compile(r"(?<![A-Za-z])(?:amount\s*due|total\s*due|total|balance\s*due|amount|billed\s+amount(?:\s*\([^)]*\))?)\s*[:.]?\s*(?:USD|EUR|IDR|SGD|USDT|\$)?\s*([0-9](?:[0-9.,]*[0-9])?)", re.I)
_CORRECTION = re.compile(r"\b(?:replaces|supersedes|superseded|correction|corrected|revised|amended|instead\s+of)\b", re.I)

def ambiguity_checks(fields, checks):
    """One document should name one amount and one reference. If it names several or corrects another document, a person should read it."""
    body = fields.get("raw_body", "")
    vals, ambiguous = set(), []
    for m in _LABELLED_AMOUNT.finditer(body):
        v, amb = numbers.parse(m.group(1), None)
        if v is not None:
            vals.add(round(v, 2))
        if amb:
            ambiguous.append(m.group(1))
    if fields.get("meta", {}).get("amount_ambiguous"):
        ambiguous.append(fields["meta"]["amount_ambiguous"])
    if ambiguous:
        _add(checks, "ambiguous_number_format", "fail", f"the amount '{ambiguous[0]}' could be read two ways (1.250 is one thousand two hundred fifty in Europe and Indonesia, one and a quarter in English); a person should confirm")
        return "flag"
    if len(vals) > 1:
        _add(checks, "ambiguous_amount", "fail", f"the document names {len(vals)} different amounts ({', '.join(f'{v:g}' for v in sorted(vals))}); filing one of them silently could be wrong")
        return "flag"
    if _CORRECTION.search(body):
        _add(checks, "correction_notice", "fail", "the document says it corrects, replaces or revises something else; a person should confirm which one counts")
        return "flag"
    return None
