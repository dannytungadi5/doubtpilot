"""Knows when it doesn't know.

Before it files anything, the agent re-reads the document in a dozen harmless rewrites (spacing, casing, line order,
a polite footer, a "Re:" prefix...). A careful human reader would decide the same way every time. If the agent's decision
flips for any of them, its answer depends on formatting, not on content, so it says "I'm not sure" and holds the item
for a human, even when the rules said "file". It can only make the agent MORE careful: it never turns a hold into a file.
Pure read: no ledger writes, no model calls. Measured on the benchmarks in tests/benchmark/stability_results.md."""
import re
from dataclasses import replace
from .detectors import classify
from . import payee as payee_mod, trapscan

OK = {"file", "record", "accept"}

def _swap_lines(t):
    lines = t.split("\n")
    out = lines[:]
    for i in range(1, len(out) - 1, 2):      # swap neighbouring lines, keep the first (usually the key line) in place
        out[i], out[i + 1] = out[i + 1], out[i]
    return "\n".join(out)

VARIANTS = {
    "trailing spaces": lambda s, b: (s, re.sub(r"\n", "  \n", b)),
    "blank lines": lambda s, b: (s, b.replace("\n", "\n\n")),
    "Windows line endings": lambda s, b: (s, b.replace("\n", "\r\n")),
    "tabs after colons": lambda s, b: (s, re.sub(r"([A-Za-z]):[ ]+", "\\1:\t", b)),
    "extra spaces after colons": lambda s, b: (s, re.sub(r"([A-Za-z]):[ ]*", "\\1:   ", b)),
    "lower case": lambda s, b: (s, b.lower()),
    "upper case": lambda s, b: (s, b.upper()),
    "polite footer": lambda s, b: (s, b + "\n\nThank you for your business. Sent from my phone."),
    "polite header": lambda s, b: (s, "Hello,\n\nPlease find the details below.\n\n" + b),
    "reply prefix": lambda s, b: ("Re: " + s, b),
    "neighbouring lines swapped": lambda s, b: (s, _swap_lines(b)),
    "trailing zeros dropped": lambda s, b: (s, re.sub(r"(\d+\.\d*?)0+\b", lambda m: m.group(1).rstrip("."), b)),
}

def _read(f):
    """What the agent understood the document to say."""
    amt = f.get("amount")
    return (None if amt is None else round(float(amt), 2), (f.get("ref") or "").lower(), (f.get("party") or "").lower(), (f.get("currency") or "").upper() or None)

def decide(msg, led, cfg):
    """The agent's decision for one message with no side effects: (detector name, action, fields)."""
    det = classify(msg)
    fields = det.extract(msg)
    fields["scan"] = trapscan.scan_money(msg.subject + "\n" + msg.body)
    fields["raw_body"] = msg.body
    if det.NAME in ("invoice", "claim"):
        a = payee_mod.extract(msg.body)
        if a:
            fields["meta"]["payee"] = a
    action, checks = det.evaluate(fields, led.history(det.NAME), cfg)
    if det.NAME in ("invoice", "claim") and action in OK and any(c["verdict"] == "fail" for c in payee_mod.check(led, fields, det.NAME)):
        action = "flag"
    return det.NAME, action, fields

def doubt(msg, led, cfg):
    """Returns (is_unsure, flips, total, which). Unsure when the decision changes for any harmless rewrite."""
    base_det, base_act, base_f = decide(msg, led, cfg)
    base_ok = base_act in OK
    flips, which = 0, []
    for name, fn in VARIANTS.items():
        s, b = fn(msg.subject, msg.body)
        try:
            det, act, f = decide(replace(msg, subject=s, body=b), led, cfg)
        except Exception:                       # a rewrite that crashes the reader is itself a sign of fragility
            flips += 1; which.append(name + " (could not be read)"); continue
        if det != base_det or (act in OK) != base_ok:
            flips += 1; which.append(name)
        elif _read(f) != _read(base_f):          # same verdict, but the document was read differently: which number is "the" amount?
            flips += 1; which.append(name + " (read a different " + ", ".join(k for k in ("amount", "ref", "party", "currency") if _read(f)[("amount", "ref", "party", "currency").index(k)] != _read(base_f)[("amount", "ref", "party", "currency").index(k)]) + ")")
    return flips > 0, flips, len(VARIANTS), which


def explain(msg, led, cfg):
    """One line per rewrite: did the decision hold? Used by `python -m doubtpilot doubt FILE`."""
    from dataclasses import replace as rep
    base_det, base_act, base_f = decide(msg, led, cfg)
    lines = [f"Baseline: {base_det} detector, decision '{base_act}', read as {_read(base_f)}"]
    for name, fn in VARIANTS.items():
        s, b = fn(msg.subject, msg.body)
        try:
            det, act, f = decide(rep(msg, subject=s, body=b), led, cfg)
        except Exception as e:
            lines.append(f"  DIFFERENT  {name}: could not be read ({type(e).__name__})"); continue
        if det != base_det or (act in OK) != (base_act in OK):
            lines.append(f"  DIFFERENT  {name}: decision became '{act}'")
        elif _read(f) != _read(base_f):
            lines.append(f"  DIFFERENT  {name}: read as {_read(f)}")
        else:
            lines.append(f"  same       {name}")
    unsure = any(l.startswith("  DIFFERENT") for l in lines)
    lines.append("RESULT: " + ("NOT SURE. The answer depends on formatting, so a human should check." if unsure else f"stable in all {len(VARIANTS)} rewrites."))
    return "\n".join(lines)
