"""Card-fraud detector: watches card transaction alerts, catches the fraud patterns
banks miss first - card-testing micro-charges, duplicates, odd-hour spikes, velocity."""
import re
from statistics import median
from .. import policy, numbers

NAME = "card"
KEYWORDS = ["card alert", "charged", "card ending", "transaction alert"]
MICRO_CHARGE_MAX = 2.0
ODD_HOUR_MIN_AMOUNT = 100.0
ODD_HOURS = (1, 2, 3, 4, 5)
NEW_MERCHANT_BIG_AMOUNT = 500.0
VELOCITY_LIMIT = 5

_AMT_RE = re.compile(r"(?:charged|spent|purchase\s+of)\s+(USD|EUR|IDR|SGD|\$)?\s*([0-9](?:[0-9.,]*[0-9])?)", re.I)
_CARD_RE = re.compile(r"card\s+ending\s+(\d{3,4})", re.I)
_AT_RE = re.compile(r"\bat\s+([A-Z][A-Za-z0-9' .&*-]{2,40}?)(?:\s+on\s|\n|$)", re.I)
_TS_RE = re.compile(r"on\s+([0-9]{4}-[0-9]{2}-[0-9]{2})(?:\s+at\s+([0-9]{1,2}):([0-9]{2})\s*(AM|PM)?)?", re.I)
_SYMBOLS = {"$": "USD"}

def extract(msg) -> dict:
    text = msg.subject + "\n" + msg.body
    fields = {"ref": None, "party": None, "subject": None, "amount": None,
              "currency": None, "doc_date": None, "meta": {}}
    m = _CARD_RE.search(text)
    if m:
        fields["subject"] = m.group(1)
    m = _AMT_RE.search(text)
    if m:
        fields["currency"] = _SYMBOLS.get(m.group(1), m.group(1)) if m.group(1) else None
        fields["amount"], amb = numbers.parse(m.group(2), fields["currency"])
        if amb:
            fields["meta"]["amount_ambiguous"] = m.group(2)
    m = _AT_RE.search(text)
    if m:
        p = m.group(1).strip()
        fields["party"] = p.title() if (p.isupper() or p.islower()) else p      # BEAN BAR and bean bar are Bean Bar
    m = _TS_RE.search(text)
    hour = None
    if m:
        if m.group(2) is None:                      # date only: the odd-hour check stays neutral
            fields["doc_date"] = m.group(1)
        else:
            hour = int(m.group(2)) % 12 + (12 if (m.group(4) or "").upper() == "PM" else 0) if m.group(4) else int(m.group(2))
            fields["doc_date"] = f"{m.group(1)} {hour:02d}:{m.group(3)}"
    fields["meta"] = {"card": fields["subject"], "hour": hour}
    if fields["party"] and fields["amount"] is not None and fields["doc_date"]:
        fields["ref"] = f"{fields['subject']}|{fields['party']}|{fields['amount']}|{fields['doc_date']}"
    labels = {"party": "merchant", "subject": "card", "amount": "amount", "doc_date": "timestamp"}
    fields["missing"] = [labels[k] for k in ("party", "subject", "amount", "doc_date") if fields[k] is None]
    return fields

def evaluate(fields, history, cfg):
    checks = []
    blocked = policy.common_checks(fields, cfg, checks)
    if blocked:
        return blocked, checks

    def add(name, verdict, reason):
        checks.append({"check": name, "verdict": verdict, "reason": reason})

    if fields.get("meta", {}).get("amount_ambiguous"):
        add("ambiguous_number_format", "fail", f"the amount '{fields['meta']['amount_ambiguous']}' could be read two ways; a person should confirm")
        return "flag", checks
    if len(_AMT_RE.findall(fields.get("raw_body", ""))) > 1:
        add("several_charges", "fail", "this alert lists more than one charge and only the first is read; a person should look at the whole alert")
        return "flag", checks

    merchant_seen = any(h["party"] == fields["party"] for h in history)
    usd = policy.usd(fields["amount"], fields["currency"])
    twin = None if merchant_seen else policy.lookalike(fields["party"], {h["party"] for h in history})
    if twin:
        add("lookalike_merchant", "fail", f"merchant '{fields['party']}' imitates known merchant '{twin}'")
        return "flag", checks
    add("lookalike_merchant", "pass", "no look-alike of a known merchant")
    if usd is not None and usd <= MICRO_CHARGE_MAX and not merchant_seen:
        add("micro_charge", "fail",
            f"sub-{MICRO_CHARGE_MAX:.0f} charge at unseen merchant - classic card-testing probe")
        return "flag", checks
    add("micro_charge", "pass", "not a micro-charge probe")

    day = (fields["doc_date"] or "")[:10]
    if any(h["party"] == fields["party"] and h["amount"] == fields["amount"] and (h.get("doc_date") or "")[:10] == day for h in history):
        add("duplicate_charge", "fail",
            f"same merchant + amount ({fields['party']} {fields['amount']}) already recorded the same day")
        return "flag", checks
    add("duplicate_charge", "pass", "no identical prior charge")

    hour = fields["meta"].get("hour")
    if hour in ODD_HOURS and usd and usd > ODD_HOUR_MIN_AMOUNT:
        add("odd_hour", "fail", f"charge of {fields['amount']} at {hour:02d}:00 local")
        return "flag", checks
    add("odd_hour", "pass", "hour and amount unremarkable")

    if not merchant_seen and usd and usd > NEW_MERCHANT_BIG_AMOUNT:
        add("new_merchant_big", "fail",
            f"first charge at {fields['party']} above {NEW_MERCHANT_BIG_AMOUNT:.0f}")
        return "flag", checks
    add("new_merchant_big", "pass", "merchant known or amount modest")

    same_day = [h for h in history if (h.get("doc_date") or "")[:10] == day]
    if len(same_day) >= VELOCITY_LIMIT:
        add("velocity", "fail", f"{len(same_day)+1} charges on this card in one day")
        return "flag", checks
    add("velocity", "pass", f"{len(same_day)+1} charge(s) today")

    past = [h["amount"] for h in history if h["party"] == fields["party"] and h.get("amount")]
    if len(past) >= 2 and fields["amount"]:
        med = median(past)
        if fields["amount"] > med * cfg.amount_spike_factor:
            add("merchant_spike", "fail", f"amount {fields['amount']} > {cfg.amount_spike_factor}x median {med:.2f} at this merchant")
            return "flag", checks
        add("merchant_spike", "pass", f"within {cfg.amount_spike_factor}x merchant median")
    else:
        add("merchant_spike", "pass", "not enough merchant history")
    return "record", checks
