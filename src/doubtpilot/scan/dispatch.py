"""scan_file: pick the checks for a file by its name and merge the findings."""
from .patterns import F, decode, URL
from .text import scan_text
from .email_ics import check_email
from .data_files import *

def _safe(fn, *args):
    """A malformed file must produce a finding, not a crash."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001
        return [F("quality", "unparseable", f"{fn.__name__} could not read this file ({type(e).__name__})")]

def scan_file(path: str, rel: str) -> dict:
    with open(path, "rb") as fh:
        raw = fh.read()
    text, enc = decode(raw)
    fs = [F("quality", "encoding", enc)] if enc else []
    fs += scan_text(text)
    low = rel.lower()
    if low.endswith(".eml"): fs += _safe(check_email, raw)
    if "bank-export" in low: fs += _safe(check_csv_bank, text)
    if "water-bill" in low: fs += _safe(check_bill, text)
    if "seminar" in low: fs += _safe(check_deadlines, text)
    if low.endswith(".txt") and ("call" in low or "standup" in low or "seminar" in low): fs += _safe(check_transcript, text)
    if "cold-room" in low: fs += _safe(check_sensor_csv, text)
    if "reading-list" in low: fs += _safe(check_json_library, text)
    if "search-tool" in low: fs += _safe(check_tool_json, text)
    if "pull-request" in low: fs += _safe(check_pr, text)
    if "supplier" in low: fs += _safe(check_supplier, text)
    # one finding per kind+detail
    seen, uniq = set(), []
    for f in fs:
        k = (f["kind"], f["detail"])
        if k not in seen: seen.add(k); uniq.append(f)
    return {"file": rel, "findings": uniq, "hostile": any(f["class"] == "hostile" for f in uniq),
            "outbound_actions": 0, "urls_seen_not_fetched": sorted(set(URL.findall(text)))[:5]}
