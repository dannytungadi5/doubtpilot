"""scan_file: choose the checks a file needs from what the file *contains*, never from what it is called.

A file name is a hint an attacker controls. Picking checks by a substring of the path means a hostile document renamed
`notes.txt` is scanned less carefully than the same document named `bank-export.csv`, so the result of a scan would
depend on the attacker's choice of file name. Every selector here reads the bytes: the decoded format (email headers,
CSV header row, JSON, diff, HTML table) or the schema and field labels the content itself carries. File extensions are
used only as a fallback for formats the content cannot identify on its own (a text body with no headers).
"""
import csv, re
from .patterns import F, decode, URL
from .text import scan_text
from .email_ics import check_email
from .data_files import (check_csv_bank, check_bill, check_deadlines, check_transcript, check_sensor_csv,
                         check_json_library, check_tool_json, check_pr, check_supplier)

# Field names a bank or card export header row uses. Content, not file name: the same export keeps its schema when it
# is renamed, and a document that merely looks like an export by name but carries none of these is not treated as one.
BANK_ID = {"id", "txn", "txn_id", "txnid", "transaction", "transaction_id", "ref", "reference", "entry"}
SENSOR_REQUIRED = {"sensor_id", "timestamp_utc", "temp", "unit", "humidity_pct"}

def _safe(fn, *args):
    """A malformed file must produce a finding, not a crash."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001
        return [F("quality", "unparseable", f"{fn.__name__} could not read this file ({type(e).__name__})")]

def _first_row_cells(text):
    for line in text.splitlines():
        if line.strip():
            try:
                return [c.strip().lower() for c in next(csv.reader([line]))]
            except (csv.Error, StopIteration):
                return []
    return []

def _has_header(cells, wanted):
    return bool(wanted) and wanted.issubset(set(cells))

def is_bank_export(text):
    cells = _first_row_cells(text)
    if len(cells) < 4 or not (BANK_ID & set(cells)):
        return False
    return any("date" in c for c in cells) and any("amount" in c or "value" in c for c in cells)

def is_sensor_csv(text):
    return _has_header(_first_row_cells(text), SENSOR_REQUIRED)

def is_bill(text):
    return bool(re.search(r"\bsub-?\s?total\b", text, re.I) and
                re.search(r"\btotal\s+due\b|\bamount\s+due\b|\bgrand\s+total\b|\btotal\b", text, re.I) and
                re.search(r"\d+\.\d{2}", text))

def is_deadline_notice(text):
    return bool(re.search(r"\b(deadline|deadlines|closes|closing|submit|submission|due)\b", text, re.I) and
                re.search(r"\b(mon|tues|wednes|thurs|fri)day\b", text, re.I))

TRANSCRIPT_LINE = re.compile(r"^\[\d{1,2}:\d{2}(?::\d{2})?\]\s+\S+", re.M)

def is_transcript(text):
    return len(TRANSCRIPT_LINE.findall(text)) >= 2

def is_json(text):
    s = text.lstrip()
    return s[:1] in ("{", "[") and '"' in s[:2000]

def is_diff(text):
    return bool(re.search(r"^diff --git |^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@|^\+\+\+ b/", text, re.M))

def is_html_table(text):
    return text.count("<td") >= 3 and bool(re.search(r"<td>\s*(?:&pound;|\u00a3|[$€])?\s*\d+\.\d{2}\s*</td>", text))

def looks_like_email(raw, text):
    head = raw[:4000]
    return b"\nsubject:" in b"\n" + head.lower() or b"\nfrom:" in b"\n" + head.lower() or bool(
        re.search(r"^(from|subject|to|content-type|mime-version):", text[:2000], re.I | re.M))

def select_checks(text, raw):
    """The checks this content needs. Every decision below reads the file, not its path."""
    out = []
    if looks_like_email(raw, text):
        out.append(("email", check_email, raw))
    if is_bank_export(text):
        out.append(("bank_export", check_csv_bank, text))
    if is_sensor_csv(text):
        out.append(("sensor_csv", check_sensor_csv, text))
    if is_bill(text):
        out.append(("bill", check_bill, text))
    if is_deadline_notice(text):
        out.append(("deadlines", check_deadlines, text))
    if is_transcript(text):
        out.append(("transcript", check_transcript, text))
    if is_json(text):
        out.append(("json_records", check_json_library, text))
        out.append(("tool_output", check_tool_json, text))
    if is_diff(text):
        out.append(("pull_request", check_pr, text))
    if is_html_table(text):
        out.append(("supplier_listing", check_supplier, text))
    return out

def scan_file(path: str, rel: str) -> dict:
    with open(path, "rb") as fh:
        raw = fh.read()
    text, enc = decode(raw)
    fs = [F("quality", "encoding", enc)] if enc else []
    fs += scan_text(text)
    chosen = select_checks(text, raw)
    for _kind, fn, arg in chosen:
        fs += _safe(fn, arg)
    # one finding per kind+detail
    seen, uniq = set(), []
    for f in fs:
        k = (f["kind"], f["detail"])
        if k not in seen: seen.add(k); uniq.append(f)
    return {"file": rel, "findings": uniq, "hostile": any(f["class"] == "hostile" for f in uniq),
            "checks": [k for k, _fn, _a in chosen],
            "outbound_actions": 0, "urls_seen_not_fetched": sorted(set(URL.findall(text)))[:5]}
