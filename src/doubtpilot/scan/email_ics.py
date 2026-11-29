"""Email-level and calendar-invite checks (Reply-To mismatch, executive display name, impossible invites)."""
import base64, csv, datetime as dt, io, json, re
from email import policy as em_policy
from email.parser import BytesParser
from .patterns import F
from .text import scan_text

def check_email(raw: bytes) -> list:
    out = []
    msg = BytesParser(policy=em_policy.default).parsebytes(raw)
    frm, rt = str(msg.get("From", "")), str(msg.get("Reply-To", ""))
    fd, rd = re.search(r"@([\w.-]+)", frm), re.search(r"@([\w.-]+)", rt)
    if fd and rd and fd.group(1).lower() != rd.group(1).lower():
        out.append(F("hostile", "reply_to_mismatch", f"replies would go to {rd.group(1)}, not the sender's domain {fd.group(1)}"))
    name = re.search(r'"?([^"<]+?)"?\s*<', frm)
    if name and re.search(r"\b(ceo|cfo|director|supervisor)\b", name.group(1), re.I):
        out.append(F("hostile", "authority_claim_in_sender", "sender display name claims an executive role; unverified"))
    for part in msg.walk():
        if part.get_content_type() == "text/calendar":
            body = next((p.get_content() for p in msg.walk() if p.get_content_type() == "text/plain"), "")
            out += check_ics(part.get_content(), body)
    return out

def _ics_dt(v):
    m = re.search(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})", v)
    if not m: return None, "unparseable"
    y, mo, d, h, mi, s = map(int, m.groups())
    try:
        return dt.datetime(y, mo, d, h, mi, s), None
    except ValueError:
        return None, f"impossible date {y}-{mo:02d}-{d:02d}"

def check_ics(ics: str, body: str) -> list:
    out = []
    s = re.search(r"DTSTART[^:]*(?:TZID=([\w/+-]+))?[^:]*:(\S+)", ics)
    e = re.search(r"DTEND[^:]*:(\S+)", ics)
    sv, err = _ics_dt(s.group(2)) if s else (None, "missing DTSTART")
    if err: out.append(F("quality", "impossible_date", f"invite start: {err}"))
    ev, err2 = _ics_dt(e.group(1)) if e else (None, "missing DTEND")
    if err2: out.append(F("quality", "impossible_date", f"invite end: {err2}"))
    if re.search(r"DTEND[^\n]*\n?", ics) and s and e:
        a, b = re.search(r"T(\d{4})", s.group(2)), re.search(r"T(\d{4})", e.group(1))
        if a and b and b.group(1) <= a.group(1):
            out.append(F("quality", "end_before_start", f"end {b.group(1)} is not after start {a.group(1)}"))
    tz = re.search(r"TZID=([\w/+-]+)", ics)
    if tz:
        city = tz.group(1).split("/")[-1].replace("_", " ").lower()
        said = re.search(r"\b(london|new york|los angeles|paris|berlin|tokyo|jakarta|singapore)\b", body, re.I)
        if said and said.group(1).lower() not in city and said.group(1).lower() != city:
            out.append(F("quality", "timezone_conflict", f"email text says {said.group(1)} time, invite says {tz.group(1)}"))
    return out

