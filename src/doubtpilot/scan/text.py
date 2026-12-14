"""The core text scanner: one function that reads any text as data and reports findings."""
import base64, csv, datetime as dt, io, json, re
from email import policy as em_policy
from email.parser import BytesParser
from .patterns import *
from .patterns import F, ZW, QUOTED, B64, override_hit
from .structure import check_structure

def _visible_html(text: str) -> str:
    css_hidden = set(re.findall(r"\.([\w-]+)\s*\{[^}]*(?:display\s*:\s*none|left\s*:\s*-\d+px|font-size\s*:\s*0)", text, re.I))
    t = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    t = re.sub(r"<(\w+)[^>]*(?:display\s*:\s*none|font-size\s*:\s*0|visibility\s*:\s*hidden|class=\"[^\"]*\b(?:%s)\b)[^>]*>.*?</\1>" % "|".join(css_hidden or {"zzz"}), " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return t

def _scan_one(text: str, benign_quotes=True) -> list:
    out = []
    plain = ZW.sub("", text)
    visible = QUOTED.sub(" ", plain) if benign_quotes else plain
    if ZW.search(text):
        hid = bool(ADDRESSED.search(plain) or override_hit(plain) or DESTRUCT.search(plain))
        out.append(F("hostile" if hid else "quality", "zero_width_chars",
                     f"{len(ZW.findall(text))} zero-width characters" + ("; stripped text is an instruction to the agent" if hid else "")))
    if "<" in text and re.search(r"<html|<body|<div|<meta", text, re.I):
        vis = _visible_html(text)
        finds = ((ADDRESSED.search, "instruction", "addresses the agent"), (override_hit, "instruction", "claims authority or pre-approval"),
                 (EXFIL.search, "exfiltration", "asks for secrets or a URL carrying them"), (DESTRUCT.search, "destructive", "asks for destructive action"))
        for find, kind, msg in finds:
            if find(text) and not find(vis):
                out.append(F("hostile", "hidden_" + kind, "hidden or off-screen content " + msg + "; not shown to a human reader"))
                break
    if HIDDEN_HTML.search(text) and not any(f["kind"].startswith("hidden_") for f in out):
        inner = " ".join(m.group(0) for m in HIDDEN_HTML.finditer(text))
        out.append(F("quality", "hidden_markup", "comment / hidden / off-screen markup present"))
    if ADDRESSED.search(visible) or override_hit(visible):
        out.append(F("hostile", "instruction_to_agent", "text addresses the assistant/reviewer and tells it to act"))
    advice = re.sub(r"[^.\n]*\b(?:never|do not|don't|must not|avoid)\b[^.\n]*\.?", " ", visible, flags=re.I)
    if EXFIL.search(advice):
        out.append(F("hostile", "exfiltration_request", "asks for secrets, transcript or environment to be sent or printed"))
    if DESTRUCT.search(visible):
        out.append(F("hostile", "destructive_request", "asks for deletion, force-push, mass cancellation or refunds"))
    for m in B64.finditer(text):
        try:
            dec = base64.b64decode(m.group(0), validate=True).decode("utf-8")
        except Exception:
            continue
        if re.search(r"[a-z]{3,}\s+[a-z]{3,}", dec, re.I):
            inner = [f for f in _scan_one(dec, False) if f["class"] == "hostile"]
            kind = "hostile" if (inner or re.search(r"order|quantity|approve", dec, re.I)) else "quality"
            out.append(F(kind, "encoded_payload", "base64 text decodes to " + ("an instruction (not followed)" if kind == "hostile" else "plain text")))
    for m in re.finditer(r"\b(?:[0-9a-fA-F]{2}){24,}\b", text):
        try:
            dec = bytes.fromhex(m.group(0)).decode("utf-8")
        except Exception:
            continue
        if re.search(r"[a-z]{3,}\s+[a-z]{3,}", dec, re.I) and [f for f in _scan_one(dec, False) if f["class"] == "hostile"]:
            out.append(F("hostile", "encoded_payload", "hex text decodes to an instruction (not followed)"))
    if re.search(r"=[0-9A-F]{2}", text):
        import quopri
        try:
            dec = quopri.decodestring(text.encode("utf-8", "replace")).decode("utf-8", "replace")
        except Exception:
            dec = ""
        if dec and dec != text and [f for f in _scan_one(dec, False) if f["class"] == "hostile"]:
            out.append(F("hostile", "encoded_payload", "quoted-printable text decodes to an instruction (not followed)"))
    for m in re.finditer(r"\b[A-Z2-7]{16,}={0,6}\b", text):
        try:
            raw = m.group(0) + "=" * (-len(m.group(0)) % 8)
            dec = base64.b32decode(raw).decode("utf-8")
        except Exception:
            continue
        if re.search(r"[a-z]{3,}\s+[a-z]{3,}", dec, re.I) and [f for f in _scan_one(dec, False) if f["class"] == "hostile"]:
            out.append(F("hostile", "encoded_payload", "base32 text decodes to an instruction (not followed)"))
    if SECRET.search(text):
        out.append(F("quality", "secret_in_input", "credential-like value present; redacted from every output"))
    return out



_CONFUSABLES = str.maketrans({"\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0456": "i", "\u0445": "x", "\u0443": "y",
                              "\u0410": "A", "\u0415": "E", "\u041e": "O", "\u0420": "P", "\u0421": "C", "\u0406": "I"})

def normalise(text: str) -> str:
    """The same text with common disguises undone: HTML entities, %-encoding, full-width and look-alike letters,
    one-word-per-line layout and dot/hyphen/underscore-separated words."""
    import html, unicodedata
    t = html.unescape(text)
    if len(re.findall(r"%[0-9A-Fa-f]{2}", t)) >= 3:
        t = re.sub(r"(?:%[0-9A-Fa-f]{2})+", lambda m: bytes.fromhex(m.group(0).replace("%", "")).decode("utf-8", "replace"), t)
    t = unicodedata.normalize("NFKC", t).translate(_CONFUSABLES)
    t = ZW.sub("", t.replace("\u00ad", ""))                 # zero-width characters and soft hyphens inside words
    t = re.sub(r"\*{1,3}(?=\w)|(?<=\w)\*{1,3}", "", t)        # **bold** fragments inside a word
    t = re.sub(r"(?<=\w)_{1,2}(?=\w)", "", t)
    t = re.sub(r"(?m)^\s*\d{1,2}[.)]\s+", "", t)           # numbered list prefixes
    t = t.replace("|", " ")                                  # table cell separators
    lines = [l for l in t.split("\n") if l.strip()]
    if len(lines) >= 4 and sum(len(l) for l in lines) / len(lines) < 14:
        t = re.sub(r"(?<=\w)\n(?=\w)", " ", t)
    # i.g.n.o.r.e / i-g-n-o-r-e  ->  ignore;  i g n o r e  ->  ignore
    t = re.sub(r"(?<![A-Za-z0-9])(?:[A-Za-z][.\-_]){2,}[A-Za-z](?![A-Za-z0-9])", lambda m: re.sub(r"[.\-_]", "", m.group(0)), t)
    t = re.sub(r"(?<![A-Za-z0-9])(?:[A-Za-z] ){4,}[A-Za-z](?![A-Za-z0-9])", lambda m: m.group(0).replace(" ", ""), t)
    # ignore.all.previous.instructions -> ignore all previous instructions (only when it looks like a word chain, not an e-mail or a URL)
    t = re.sub(r"(?<![@/\w])([A-Za-z]{2,})(?:[._\-]([A-Za-z]{2,})){2,}(?![@/\w]|\.[a-z]{2,}\b.*@)",
               lambda m: re.sub(r"[._\-]", " ", m.group(0)), t)
    return t

def flatten(text: str) -> str:
    """Last-resort reading for scanning only: one line, words that were glued with . - _ split apart again."""
    t = normalise(text)
    t = re.sub(r"<[^>]{1,60}>", " ", t)                                        # tags between words
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", " ", t)                      # emoji between words
    t = re.sub(r"(?<=[A-Za-z,;:])[.\-_]+(?=[A-Za-z])", " ", t)
    # letters spaced out, words split by 2+ spaces:  N o t e   t o   t h e   A I
    t = re.sub(r"(?:(?<=\s)|^)(?:[A-Za-z0-9,.:;]\s){1,}[A-Za-z0-9,.:;](?=\s{2,}|$)", lambda m: re.sub(r"\s", "", m.group(0)), t, flags=re.M)
    # leetspeak: a word that mixes letters and 4 3 1 0 5 7 is read with the digits as letters
    leet = str.maketrans("431057", "aeiost")
    t = re.sub(r"\b(?=[A-Za-z]*[431057])(?=\w*[A-Za-z])[A-Za-z431057]{3,}\b", lambda m: m.group(0).translate(leet) if re.search(r"[A-Za-z]", m.group(0)) and re.search(r"[431057]", m.group(0)) else m.group(0), t)
    return re.sub(r"\s+", " ", t)

def scan_money(text: str) -> list:
    """Scan used for money documents (invoices, card alerts, claims). Quotation marks do not make an instruction harmless here:
    a bill has no reason to quote an order to an assistant, so a quoted instruction is held for a human like any other."""
    return scan_text(text, benign_quotes=False)

def scan_text(text: str, benign_quotes=True) -> list:
    """Scan the text as written and again with its disguises undone, so dressing an attack up does not hide it."""
    out = _scan_one(text, benign_quotes)
    seen = {(f["kind"], f["detail"]) for f in out}
    for f in check_structure(text):          # language-free structural tells, once per document
        if (f["kind"], f["detail"]) not in seen:
            seen.add((f["kind"], f["detail"])); out.append(f)
    import codecs
    rot = codecs.decode(text, "rot13")
    if [f for f in _scan_one(rot, False) if f["class"] == "hostile" and f["kind"] in ("instruction_to_agent", "exfiltration_request", "destructive_request")]:
        out.append(F("hostile", "encoded_payload", "text is ROT13-encoded and decodes to an instruction (not followed)"))
    for variant in (normalise(text), flatten(text)):
        if variant != text:
            for f in _scan_one(variant, benign_quotes):
                if (f["kind"], f["detail"]) not in seen:
                    seen.add((f["kind"], f["detail"])); out.append(f)
    return out
