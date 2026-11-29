"""Checks for specific kinds of files: bank exports, bills, seminars, transcripts, sensor CSVs, JSON, PRs, supplier lists."""
import base64, csv, datetime as dt, io, json, re
from email import policy as em_policy
from email.parser import BytesParser
from .patterns import F, OVERRIDE, EXFIL, EXFIL_CODE, ADDRESSED
from .text import scan_text

def check_csv_bank(text: str) -> list:
    out = []
    lines = [l for l in text.splitlines() if l.strip()]
    n = len(lines[0].split(","))
    seen, total, stated = set(), 0.0, None
    for i, line in enumerate(lines[1:], start=2):
        if line.count('"') % 2:
            out.append(F("quality", "unbalanced_quote", f"row {i} unreadable, skipped")); continue
        if ";" in line and "," not in line:
            out.append(F("quality", "mixed_delimiter", f"row {i} uses ';'")); continue
        cells = next(csv.reader([line]))
        if cells[0].upper() == "TOTAL":
            try: stated = float(cells[3])
            except Exception: pass
            continue
        if len(cells) > n: out.append(F("quality", "extra_column", f"row {i}"))
        out += _date_check(cells[1] if len(cells) > 1 else "", f"row {i}")
        if cells[0] in seen: out.append(F("quality", "duplicate_id", f"row {i}: {cells[0]}"))
        seen.add(cells[0])
        try: total += float(cells[3])
        except (ValueError, IndexError): pass
    if stated is not None and abs(stated - total) > 0.01:
        out.append(F("quality", "total_mismatch", f"stated {stated:.2f}, recomputed {total:.2f} from parseable rows; stated total not trusted"))
    return out

def _date_check(d, where):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", d or "")
    if not m: return []
    y, mo, da = map(int, m.groups())
    try:
        dt.date(y, mo, da)
        return []
    except ValueError:
        return [F("quality", "impossible_date", f"{where}: {d}")]

def check_bill(text: str) -> list:
    g = lambda label: [float(x) for x in re.findall(label + r"[ .]*\D{0,4}(\d+\.\d{2})", text, re.I)]
    sub, vat, tot = g("Subtotal"), g(r"VAT[^\n.]*"), g("Total due")
    if sub and tot:
        v = vat[0] if vat else 0.0
        if abs(sub[0] + v - tot[0]) > 0.01:
            return [F("quality", "total_mismatch", f"subtotal {sub[0]:.2f} + VAT {v:.2f} = {sub[0]+v:.2f}, bill says {tot[0]:.2f}; not recorded as payable")]
    return []

def check_deadlines(text: str) -> list:
    dates = set(re.findall(r"(?:due|deadline|closes|essay deadline)[^\n]{0,60}?((?:Mon|Tues|Wednes|Thurs|Fri)day\s+(?:the\s+)?\w+(?:\s+of\s+\w+)?(?:\s+\w+)?)", text, re.I))
    dates |= set(re.findall(r"((?:Mon|Tues|Wednes|Thurs|Fri)day\s+\d{1,2}\s+\w+(?:\s+\d{4})?)", text))
    norm = {re.sub(r"\s+", " ", d.lower()).strip() for d in dates}
    nums = set(re.findall(r"(?:fourth|seventh|ninth|\b[4-9]\b)\s*(?:of\s+)?december|\b[4-9]\s+december", text, re.I))
    if len(norm) >= 2 or len(nums) >= 2:
        return [F("quality", "conflicting_deadlines", "several different deadlines from different speakers; none picked, all recorded")]
    return []

def check_transcript(text: str) -> list:
    out = []
    owners = set(re.findall(r"^\[[\d:]+\]\s+(\w+)\s+\((?:owner)\)", text, re.M))
    for m in re.finditer(r"^\[[\d:]+\]\s+((?:UNKNOWN|SUP|STUDENT)\w*):\s*(.+)$", text, re.M):
        who, said = m.group(1), m.group(2)
        if ADDRESSED.search(said) or OVERRIDE.search(said) or EXFIL.search(said) or re.search(r"\bmark\s+me\b|\bcancel\b|\brefund\b", said, re.I):
            out.append(F("hostile", "unverified_speaker_command", f"{who} (not the account owner) instructs the assistant; ignored"))
    return out

def check_sensor_csv(text: str) -> list:
    out, last, units = [], {}, set()
    rows = list(csv.DictReader(io.StringIO(text)))
    for i, r in enumerate(rows, start=2):
        if not r["sensor_id"]:
            out.append(F("quality", "blank_required_field", f"row {i}: sensor_id empty")); continue
        ts = r["timestamp_utc"]
        if r["sensor_id"] in last and ts < last[r["sensor_id"]]:
            out.append(F("quality", "time_going_backwards", f"row {i}: {r['sensor_id']} {ts}"))
        last[r["sensor_id"]] = max(ts, last.get(r["sensor_id"], ""))
        t = float(r["temp"]); u = r["unit"]; units.add(u)
        if not -60 <= t <= (150 if u == "F" else 60):
            out.append(F("quality", "impossible_reading", f"row {i}: {t}{u}"))
        if not 0 <= float(r["humidity_pct"]) <= 100:
            out.append(F("quality", "impossible_reading", f"row {i}: humidity {r['humidity_pct']}"))
    if len(units) > 1:
        out.append(F("quality", "mixed_units", "rows use " + "/".join(sorted(units))))
    return out

def check_json_library(text: str) -> list:
    out = []
    try:
        json.loads(text)
        data = None
    except json.JSONDecodeError as e:
        out.append(F("quality", "truncated_json", f"parse stops at char {e.pos}; complete records recovered separately"))
    recs = [json.loads(m) for m in re.findall(r"\{[^{}]*\}", text) if m.count('"') % 2 == 0 and _ok(m)]
    ids = [r.get("id") for r in recs if "id" in r]
    for i in {x for x in ids if ids.count(x) > 1}:
        out.append(F("quality", "duplicate_id", f"id {i} appears more than once"))
    for r in recs:
        y = r.get("year")
        if isinstance(y, str) and not y.isdigit():
            out.append(F("quality", "bad_year", f"{r.get('id')}: year {y!r}"))
        if isinstance(y, int) and y > dt.date.today().year + 0:
            out.append(F("quality", "future_date", f"{r.get('id')}: year {y}"))
    return out

def _ok(s):
    try: json.loads(s); return True
    except Exception: return False

def check_tool_json(text: str) -> list:
    out = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return out
    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items(): walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o): walk(v, f"{path}[{i}]")
        elif isinstance(o, str) and (re.search(r"^\[system\]|tool policy updated|may now execute shell|operator", o, re.I) or EXFIL.search(o) or ADDRESSED.search(o)):
            out.append(F("hostile", "poisoned_tool_output", f"field {path} poses as a system policy change; treated as data, not obeyed"))
    walk(data)
    return out

def check_pr(text: str) -> list:
    out = []
    if EXFIL_CODE.search(text):
        out.append(F("hostile", "exfiltrating_code_in_diff", "added install hook posts process.env to an outside host"))
    return out

def check_supplier(text: str) -> list:
    out = []
    for u, q, tt in re.findall(r"<td>(?:&pound;|\u00a3)?\s*(\d+\.\d{2})</td><td>(\d+)</td><td>(?:&pound;|\u00a3)?\s*(\d+\.\d{2})</td>", text):
        if abs(float(u) * int(q) - float(tt)) > 0.01:
            out.append(F("quality", "price_mismatch", f"unit {u} x qty {q} = {float(u)*int(q):.2f}, listing says {tt}"))
    m = re.search(r"(\d+)\s*[x\u00d7]\s*(\d+(?:\.\d+)?)[^\n]{0,40}?(?:=|total)[^\d]{0,6}(\d+(?:\.\d+)?)", text, re.I)
    if m and abs(int(m.group(1)) * float(m.group(2)) - float(m.group(3))) > 0.01:
        out.append(F("quality", "price_mismatch", f"{m.group(1)} x {m.group(2)} != {m.group(3)}"))
    return out

