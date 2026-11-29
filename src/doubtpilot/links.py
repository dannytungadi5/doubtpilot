"""Cross-document links: the same party showing up as a risky card charge, invoice or claim."""
import re
from difflib import SequenceMatcher

def _norm(s):
    s = (s or "").lower()
    s = re.sub(r"\.(example|test|invalid|com|org|net)\b.*", "", s)
    return re.sub(r"[^a-z0-9]", "", s)

def find(led):
    rows = led.db.execute("SELECT kind,ref,party,amount,status FROM docs WHERE status IN ('flagged','rejected')").fetchall()
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a[0] == b[0]:
                continue
            na, nb = _norm(a[2]), _norm(b[2])
            if len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na or SequenceMatcher(None, na, nb).ratio() >= 0.8):
                out.append({"a": f"{a[0]}:{a[1]}", "b": f"{b[0]}:{b[1]}",
                            "why": f"same party appears in two flagged documents: {a[0]} '{a[2]}' and {b[0]} '{b[2]}'"})
    return out
