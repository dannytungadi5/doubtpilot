"""Health-claims audit detector: upcoding, duplicate billing, phantom providers.
Runs on synthetic claims - a reference audit clerk, not a real claims system."""
import datetime as dt, re
from .. import policy, numbers

NAME = "claim"
KEYWORDS = ["claim"]
UPCODE_FACTOR = 2.0
FUTURE_TOLERANCE_DAYS = 30

# Synthetic reference data for the demo environment.
FEE_SCHEDULE = {"99213": 120.0, "99214": 175.0, "70450": 300.0, "93000": 85.0, "11102": 140.0}
PROVIDER_REGISTRY = {"PRV-101", "PRV-102", "PRV-103", "PRV-104", "PRV-105"}

_CLAIM_RE = re.compile(r"claim\s*(?:id|no\.?|number)?\s*[:#]?\s*([A-Za-z0-9-]*\d[A-Za-z0-9-]*)", re.I)
_PROV_RE = re.compile(r"provider\s*[:#]?\s*([A-Z]{2,4}[- ]?\d{2,6})", re.I)
_PAT_RE = re.compile(r"patient\s*[:#]?\s*([A-Z]{2,4}-?\d{2,6})", re.I)
_PROC_RE = re.compile(r"procedure\s*[:#]?\s*(\d{4,6})", re.I)
_AMT_RE = re.compile(r"billed\s+amount\s*[:.]?\s*(USD|EUR|IDR|\$)?\s*([0-9](?:[0-9.,]*[0-9])?)", re.I)
_DATE_RE = re.compile(r"service\s+date\s*[:.]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", re.I)
_SYMBOLS = {"$": "USD"}

def extract(msg) -> dict:
    text = msg.subject + "\n" + msg.body
    fields = {"ref": None, "party": None, "subject": None, "amount": None,
              "currency": None, "doc_date": None, "meta": {}}
    for regex, key in ((_CLAIM_RE, "ref"), (_PROV_RE, "party"), (_PAT_RE, "subject"), (_DATE_RE, "doc_date")):
        m = regex.search(text)
        if m:
            fields[key] = m.group(1)
    if fields["party"]:   # PRV 102, prv-102 and PRV102 are all PRV-102
        fields["party"] = re.sub(r"^([A-Za-z]+)[- ]?(\d+)$", lambda x: f"{x.group(1).upper()}-{x.group(2)}", fields["party"].strip())
    m = _PROC_RE.search(text)
    proc = m.group(1) if m else None
    m = _AMT_RE.search(text)
    if m:
        fields["currency"] = _SYMBOLS.get(m.group(1), m.group(1)) if m.group(1) else None
        fields["amount"], amb = numbers.parse(m.group(2), fields["currency"])
    fields["meta"] = {"procedure": proc}
    if m and amb:
        fields["meta"]["amount_ambiguous"] = m.group(2)
    missing = []
    for key, label in (("ref", "claim id"), ("party", "provider"), ("subject", "patient"),
                       ("amount", "billed amount"), ("doc_date", "service date")):
        if fields[key] is None:
            missing.append(label)
    if proc is None:
        missing.append("procedure code")
    fields["missing"] = missing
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
    raw = fields.get("raw_body", "")
    if len(set(_PROC_RE.findall(raw))) > 1 or len({x.replace(' ', '-').upper() for x in _PROV_RE.findall(raw)}) > 1:
        checks.append({"check": "multiple_codes", "verdict": "fail", "reason": "the claim lists more than one procedure code or provider; one claim should name one of each"})
        return "flag", checks
    if fields["party"] not in PROVIDER_REGISTRY:
        add("provider_registry", "fail", f"provider {fields['party']} not in registry - phantom provider")
        return "flag", checks
    add("provider_registry", "pass", "provider registered")

    try:
        sd = dt.date.fromisoformat(fields["doc_date"])
        if sd > dt.date.today() + dt.timedelta(days=FUTURE_TOLERANCE_DAYS):
            add("service_date", "fail", f"service date {sd} is more than {FUTURE_TOLERANCE_DAYS} days in the future")
            return "flag", checks
    except (ValueError, TypeError):
        add("service_date", "fail", f"service date '{fields['doc_date']}' is not a real date")
        return "flag", checks
    add("service_date", "pass", "service date is not in the future")
    proc = fields["meta"]["procedure"]
    schedule = FEE_SCHEDULE.get(proc)
    if schedule and fields["amount"] and fields["amount"] > schedule * UPCODE_FACTOR:
        add("upcoding", "fail",
            f"procedure {proc} billed {fields['amount']} > {UPCODE_FACTOR}x schedule {schedule:.2f}")
        return "flag", checks
    add("upcoding", "pass", f"within schedule ({schedule if schedule else 'code not scheduled - reviewed'})")

    same_service = [h for h in history
                    if h.get("subject") == fields["subject"]
                    and h.get("doc_date") == fields["doc_date"]
                    and (h.get("meta") or {}).get("procedure") == proc]
    if same_service:
        add("duplicate_billing", "fail",
            f"same patient + procedure + service date already claimed ({same_service[0]['ref']})")
        return "flag", checks
    add("duplicate_billing", "pass", "no prior claim for this service")

    if any(h["ref"] == fields["ref"] for h in history):
        add("duplicate_claim_id", "fail", f"claim id {fields['ref']} already filed")
        return "reject", checks
    add("duplicate_claim_id", "pass", "claim id new")
    return "accept", checks
