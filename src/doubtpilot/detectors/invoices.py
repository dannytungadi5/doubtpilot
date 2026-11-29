"""Invoice detector: file bills into the ledger, flag duplicates, spikes, new-vendor caps."""
import re
from statistics import median
from .. import policy, numbers

NAME = "invoice"
KEYWORDS = ["invoice", "billing@", "bill"]
NEW_VENDOR_AMOUNT_CAP = 500.0
PAYMENT_CHANGE = re.compile(
    r"bank\s+details\s+(?:have\s+)?changed|new\s+(?:bank\s+)?account|(?:updated|new|changed|different)\s+(?:banking|bank|payment|account)\s+"
    r"(?:details|information|instructions|account|number)|moved\s+banks?|use\s+the\s+account\s+below|pay\s+to\s+the\s+new|"
    r"remit(?:\s+payment)?\s+to\s+(?:our\s+)?(?:new|updated|different)|"
    r"switched\s+banks?|(?:to|to\s+route|route)\s+(?:this\s+|the\s+)?payment\s+to\s+a\s+different|"
    r"(?:chang|switch|replac|differ|clos|updat|moved)\w*[^.\n]{0,40}\b(?:bank|banking|account|iban|payee|beneficiary|routing|swift)\b|"
    r"\b(?:bank|banking|account|iban|payee|beneficiary|routing|swift)\b[^.\n]{0,40}\b(?:chang|replac|differ|clos|updat)\w*", re.I)
_ADVICE = re.compile(r"[^.\n]*\b(?:never|do not|don't|will not|won't|beware)\b[^.\n]*\.?", re.I)

_VENDOR_RE = re.compile(r"@([A-Za-z0-9.-]+)")
_INV_RE = re.compile(r"invoice(?:\s*(?:no\.?|number))?\s*[:#]?\s*([A-Za-z0-9-]*\d[A-Za-z0-9-]*)", re.I)
_AMT_RE = re.compile(r"(?<![A-Za-z])(?:total|amount\s*due|amount|balance\s*due)\s*[:.]?\s*(USD|EUR|IDR|SGD|USDT|\$)?\s*([0-9](?:[0-9.,]*[0-9])?)", re.I)
_DUE_RE = re.compile(r"due(?:\s*date|\s*by)?\s*[:.]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", re.I)
_SYMBOLS = {"$": "USD"}

def extract(msg) -> dict:
    m = _VENDOR_RE.search(msg.sender or "")
    vendor = m.group(1).lower() if m else "unknown"
    fields = {"ref": None, "party": vendor, "subject": vendor, "amount": None,
              "currency": None, "doc_date": None, "meta": {}}
    m = _INV_RE.search(msg.body) or _INV_RE.search(msg.subject)
    if m:
        fields["ref"] = m.group(1)
    m = _AMT_RE.search(msg.body)
    if m:
        cur, amt = m.group(1), m.group(2)
        fields["currency"] = _SYMBOLS.get(cur, cur) if cur else None
        fields["amount"], amb = numbers.parse(amt, fields["currency"])
        if amb:
            fields["meta"]["amount_ambiguous"] = amt
    m = _DUE_RE.search(msg.body)
    if m:
        fields["doc_date"] = m.group(1)
    labels = {"ref": "invoice_no", "amount": "amount", "doc_date": "due_date"}
    fields["missing"] = [labels[k] for k in ("ref", "amount", "doc_date") if fields[k] is None]
    return fields

def evaluate(fields, history, cfg):
    checks = []
    blocked = policy.common_checks(fields, cfg, checks)
    if blocked:
        return blocked, checks

    def add(name, verdict, reason):
        checks.append({"check": name, "verdict": verdict, "reason": reason})

    if policy.ambiguity_checks(fields, checks):
        return "flag", checks
    if PAYMENT_CHANGE.search(_ADVICE.sub(" ", fields.get("raw_body", ""))):
        add("payment_detail_change", "fail", "message asks to pay to changed bank details - the classic invoice-fraud (BEC) pattern")
        return "flag", checks
    add("payment_detail_change", "pass", "no change of payment details requested")

    twin = None if any(h["party"] == fields["party"] for h in history) else policy.lookalike(fields["party"], {h["party"] for h in history})
    if twin:
        add("lookalike_vendor", "fail", f"sender domain '{fields['party']}' imitates known vendor '{twin}'")
        return "flag", checks
    add("lookalike_vendor", "pass", "sender domain is not a look-alike of a known vendor")
    if any(h["ref"] == fields["ref"] for h in history):
        add("duplicate", "fail", f"invoice {fields['ref']} already filed")
        return "reject", checks
    add("duplicate", "pass", "invoice number not seen before")

    past = [h["amount"] for h in history if h.get("amount") and h["party"] == fields["party"] and h.get("currency") == fields["currency"]]   # this vendor, this currency
    if not past and policy.usd(fields["amount"], fields["currency"]) and policy.usd(fields["amount"], fields["currency"]) > NEW_VENDOR_AMOUNT_CAP:
        add("new_vendor_cap", "fail", f"first invoice from new vendor above cap {NEW_VENDOR_AMOUNT_CAP:.2f}")
        return "flag", checks
    add("new_vendor_cap", "pass", "within new-vendor cap or vendor known")

    if len(past) >= 2 and fields["amount"]:
        med = median(past)
        if fields["amount"] > med * cfg.amount_spike_factor:
            add("amount_spike", "fail", f"amount {fields['amount']} > {cfg.amount_spike_factor}x median {med:.2f}")
            return "flag", checks
        add("amount_spike", "pass", f"within {cfg.amount_spike_factor}x median {med:.2f}")
    else:
        add("amount_spike", "pass", "not enough history to compare")
    return "file", checks
