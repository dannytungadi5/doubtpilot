"""Input adapters. Point DoubtPilot at a folder and drop real files in.

Supported: .eml (email), .txt / .md (plain documents, optional From:/Subject: header lines),
.html / .htm (tags stripped), .csv (bank or card export, one card alert per charge row).
Anything that cannot be parsed still becomes a message with no usable fields, so the policy
flags it for a human instead of the agent crashing or skipping it silently.
Files modified in the last moment are skipped until the next pass, so half-written files are never read.
"""
import csv, html, io, re, shutil, subprocess, time
from email import policy as em_policy
from email.parser import BytesParser
from pathlib import Path
from .mailbox import Message

SUPPORTED = (".eml", ".txt", ".md", ".html", ".htm", ".csv", ".pdf")
PDF_MAX_BYTES = 10_000_000

def _text(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace")

def _eml(path):
    return [parse_eml_bytes(path.read_bytes(), path.stem)]

def parse_eml_bytes(raw, msg_id):
    msg = BytesParser(policy=em_policy.default).parsebytes(raw)
    body, atts = "", []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_disposition() == "attachment":
            atts.append(part.get_filename() or "unnamed")
        elif part.get_content_type() == "text/plain" and not body:
            body = part.get_content()
        elif part.get_content_type() == "text/html" and not body and not msg.is_multipart():
            body = _strip_html(part.get_content())
    return Message(msg_id, str(msg.get("From", "")), str(msg.get("Subject", "")), body or "", atts)

def _pdf(path):
    """Text from a PDF through poppler's `pdftotext` (optional). If the tool is missing, or the PDF has no
    text layer (a scan), the file still becomes a record with no usable fields, which a human sees."""
    exe = shutil.which("pdftotext")
    text, note = "", ""
    if path.stat().st_size > PDF_MAX_BYTES:
        note = "PDF too large to read"
    elif not exe:
        note = "pdftotext not installed (poppler-utils); PDF text not read"
    else:
        try:   # fixed argument list, no shell, the file is only read
            r = subprocess.run([exe, "-layout", "-q", str(path), "-"], capture_output=True, timeout=15)
            text = r.stdout.decode("utf-8", errors="replace").strip()
            if not text:
                note = "PDF has no text layer (scanned image?)"
        except (subprocess.SubprocessError, OSError) as e:
            note = f"PDF could not be read ({type(e).__name__})"
    first = next((l.strip() for l in text.splitlines() if l.strip()), path.name)
    msg = Message(path.name, f"file:{path.name}", first[:80], text, [])
    if note:
        msg.subject = f"{path.name}: {note}"
    return [msg]

_ATTR_TEXT = re.compile(r"""(?is)\b(?:alt|title|content|aria-label|placeholder|value|data-[a-z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")

def _strip_html(s):
    """Tags are removed, but text a human cannot see is KEPT as text so the scanner can read it:
    comments, script bodies and the alt/title/content/aria-label/value attributes. (Style blocks are dropped.)"""
    s = re.sub(r"(?is)<style.*?</style>", " ", s)
    s = re.sub(r"(?s)<!--(.*?)-->", lambda m: "\n" + m.group(1) + "\n", s)
    s = re.sub(r"(?is)<script[^>]*>(.*?)</script>", lambda m: "\n" + m.group(1) + "\n", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", s)
    def tag(m):
        extra = " ".join((a or b) for a, b in _ATTR_TEXT.findall(m.group(0)) if (a or b).strip())
        return " " + extra + " " if extra else " "
    s = re.sub(r"(?s)<[^>]+>", tag, s)
    return re.sub(r"[ \t]+", " ", html.unescape(s)).strip()

def _plain(path):
    text = _text(path)
    if path.suffix.lower() in (".html", ".htm"):
        text = _strip_html(text)
    sender = subject = None
    lines = text.splitlines()
    while lines and re.match(r"(?i)^(from|subject):", lines[0]):
        k, _, v = lines.pop(0).partition(":")
        if k.lower() == "from": sender = v.strip()
        else: subject = v.strip()
    body = "\n".join(lines).strip()
    first = next((l.strip() for l in body.splitlines() if l.strip()), path.name)
    return [Message(path.name, sender or f"file:{path.name}", subject or first[:80], body, [])]

_COLS = {"date": ("date", "posted", "transaction date", "booking date"),
         "time": ("time",),
         "merchant": ("merchant", "description", "payee", "name", "details"),
         "amount": ("amount", "debit", "value"),
         "currency": ("currency", "ccy"),
         "card": ("card", "card last4", "last4", "card number", "account"),
         "type": ("type", "direction", "dr/cr")}

def _pick(row, field):
    for k, v in row.items():
        if k and k.strip().lower() in _COLS[field]:
            return (v or "").strip()
    return ""

def _csv(path):
    """Bank export. Credits (positive amounts when a type column says credit) are skipped.
    No time column: 12:00 is used, which keeps the odd-hour check neutral."""
    text = _text(path)
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    out = []
    for n, row in enumerate(csv.DictReader(io.StringIO(text), dialect=dialect), start=1):
        if _pick(row, "type").lower() in ("credit", "cr", "refund", "deposit"):
            continue
        amt, merchant, date = _pick(row, "amount"), _pick(row, "merchant"), _pick(row, "date")
        cur = _pick(row, "currency") or "USD"
        card = re.sub(r"\D", "", _pick(row, "card"))[-4:] or "0000"
        clean = re.sub(r"[^0-9.,-]", "", amt).replace(",", "")
        try:
            amount = f"{abs(float(clean)):.2f}"
        except ValueError:
            amount = ""
        hhmm = (_pick(row, "time") or "12:00")[:5]
        body = f"Card ending {card} charged {cur} {amount} at {merchant} on {date} at {hhmm}" \
            if amount and merchant and date else f"Unreadable row {n} in {path.name}"
        out.append(Message(f"{path.name}#{n}", f"bank-export:{path.name}", f"Card alert: card ending {card}", body, []))
    return out

def read_dir(folder, settle=0.0):
    out = []
    now = time.time()
    for p in sorted(Path(folder).iterdir()) if Path(folder).is_dir() else []:
        if not p.is_file() or p.name.startswith(".") or p.suffix.lower() not in SUPPORTED:
            continue
        if settle and now - p.stat().st_mtime < settle:
            continue
        try:
            out += _eml(p) if p.suffix.lower() == ".eml" else _csv(p) if p.suffix.lower() == ".csv" else _pdf(p) if p.suffix.lower() == ".pdf" else _plain(p)
        except Exception as e:  # noqa: BLE001 - a bad file must not stop the run
            out.append(Message(p.name, f"file:{p.name}", f"unreadable file {p.name}", "", []))
    return out


def read(cfg, settle=0.0, cancel=None):
    """The one place the agent asks for new documents: a folder (default) or a read-only IMAP mailbox."""
    if cfg.mailbox_source == "imap":
        from .imap_source import read_imap   # imported only when asked for
        return read_imap(cfg, cancel=cancel)
    return read_dir(cfg.mock_maildir, settle=settle)
