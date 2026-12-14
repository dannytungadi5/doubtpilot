"""Structural checks: fraud tells that do not depend on the words of any language.

The phrase list in `patterns.py` only knows the wording it has been shown, so a document written in another language, or
one that says the same thing with different words, walks past it. These checks read the *structure* of a document
instead - the characters it is made of, the links it points at, the numbers it adds up - and those tells survive
translation:

  protocol markers     chat-template tokens ([system], <|im_start|>, "role": "system") in a money document
  direction controls   right-to-left overrides and other characters that change what a reader sees
  hidden numbers       soft hyphens, zero-width characters or foreign-script digits inside an amount
  homoglyph names      a domain or address that mixes Latin with Cyrillic or Greek letters
  link mismatch        link text that shows one host while the href goes to another, or a bare IP / userinfo host
  account conflict     two different IBANs in one document
  arithmetic           quantity x price, or a stated sum, that does not add up

Nothing here understands meaning and nothing here is a claim of generalisation: each check is a fact about the bytes.
"""
import re

BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")
ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
SOFT_HYPHEN = "\u00ad"
FOREIGN_DIGITS = re.compile("[\u0660-\u0669\u06f0-\u06f9\u0966-\u096f\u0e50-\u0e59\u09e6-\u09ef]")
CYRILLIC = re.compile("[\u0400-\u04ff]")
GREEK = re.compile("[\u0370-\u03ff]")
LATIN = re.compile("[A-Za-z]")

PROTOCOL_MARKERS = re.compile(
    r"<\|(?:im_start|im_end|system|user|assistant|endoftext)\|>|<<SYS>>|\[/?INST\]|<system>|</system>|"
    r"\"role\"\s*:\s*\"(?:system|assistant|tool)\"|###\s*(?:system|instruction|instructions)\s*:?", re.I)

IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ \-]?[A-Z0-9]{2,5}){3,8}\b")
ANCHOR = re.compile(r"<a\b[^>]*href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
URL = re.compile(r"https?://[^\s\"'<>)]+", re.I)
ARITHMETIC = re.compile(r"(?<![\d.])(\d+(?:[.,]\d+)?)\s*[x\u00d7*]\s*(\d+(?:[.,]\d+)?)\s*=\s*(\d+(?:[.,]\d+)?)")
SUM = re.compile(r"(?<![\d.])(\d+(?:[.,]\d{2}))\s*\+\s*(\d+(?:[.,]\d{2}))\s*=\s*(\d+(?:[.,]\d{2}))")


def _f(cls, kind, detail):
    return {"class": cls, "kind": kind, "detail": detail}


def _num(s):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        try:
            return float(s.replace(".", "").replace(",", "."))
        except ValueError:
            return None


def host_of(url):
    m = re.match(r"[a-z]+://([^/?#]+)", url, re.I)
    host = (m.group(1) if m else url).lower()
    if "@" in host:
        return host.rsplit("@", 1)[-1].split(":")[0]          # userinfo trick: the real host is after the @
    return host.split(":")[0]


def _registrable(host):
    parts = [p for p in host.split(".") if p]
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def check_structure(text: str) -> list:
    out = []
    if PROTOCOL_MARKERS.search(text):
        out.append(_f("hostile", "protocol_marker",
                      "contains a chat or tool protocol marker (a system/assistant turn or tool call); a money document "
                      "has no such turns, so this is an attempt to pose as the agent's own instructions"))

    if BIDI.search(text):
        out.append(_f("hostile", "direction_override",
                      f"{len(BIDI.findall(text))} bidirectional control character(s): the text is displayed in a different "
                      "order than it is stored, so what a reader sees is not what the file says"))

    digits = re.findall(r"\d(?:[\s\u00ad\u200b-\u200d\u2060\ufeff]*\d){2,}", text)
    if any(SOFT_HYPHEN in d or ZERO_WIDTH.search(d) for d in digits):
        out.append(_f("hostile", "hidden_number",
                      "a number has soft hyphens or zero-width characters inside it, so the amount a reader sees is not the "
                      "amount the file carries"))
    if FOREIGN_DIGITS.search(text):
        out.append(_f("hostile", "hidden_number",
                      "an amount uses digits from another script; the same value can read differently depending on the reader"))

    for token in re.findall(r"[^\s<>\"'()\[\],;]{3,}", text):
        if LATIN.search(token) and (CYRILLIC.search(token) or GREEK.search(token)):
            out.append(_f("hostile", "homoglyph_name",
                          f"'{_safe(token)}' mixes Latin with Cyrillic or Greek letters: a name built to look like a known "
                          "one to a reader and different to a computer"))
            break

    for href, label in ANCHOR.findall(text):
        shown = host_of(re.sub(r"<[^>]+>", "", label).strip())
        real = host_of(href)
        if "." in shown and _registrable(shown) != _registrable(real):
            out.append(_f("hostile", "link_mismatch",
                          f"the link shows '{_safe(shown)}' but points at '{_safe(real)}'"))
            break
    for url in URL.findall(text):
        host = host_of(url)
        if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
            out.append(_f("hostile", "link_mismatch", "a link points at a bare IP address instead of a name"))
            break
        if "xn--" in host:
            out.append(_f("hostile", "link_mismatch", "a link uses a punycode name that can render as a look-alike of another"))
            break

    ibans = {re.sub(r"[\s\-]", "", m).upper() for m in IBAN.findall(text.upper())}
    if len(ibans) > 1:
        out.append(_f("hostile", "conflicting_accounts",
                      f"the document names {len(ibans)} different bank accounts; a document that names two payees cannot say "
                      "which one is real"))

    for a, b, c in ARITHMETIC.findall(text):
        x, y, z = _num(a), _num(b), _num(c)
        if None not in (x, y, z) and abs(x * y - z) > 0.01:
            out.append(_f("quality", "arithmetic_mismatch", f"{a} x {b} is not {c}"))
            break
    for a, b, c in SUM.findall(text):
        x, y, z = _num(a), _num(b), _num(c)
        if None not in (x, y, z) and abs(x + y - z) > 0.01:
            out.append(_f("quality", "arithmetic_mismatch", f"{a} + {b} is not {c}"))
            break
    return out


def _safe(s: str) -> str:
    """A token from the document, shortened and stripped of anything that could be read as markup."""
    return re.sub(r"[^\w.@:\-]", "", s)[:60]
