"""Runs the real agent on the sample documents in site/samples/ and writes site/samples.json.
The landing page shows these captured results. Nothing is decided in the browser.
Run: PYTHONPATH=src python site/build_samples.py"""
import json, os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from doubtpilot import agent, payee
from doubtpilot.config import Config

TABS = {
    "01-northwind-4471": "Invoice 4471", "03-card-micro": "Card 12", "04-claim-phantom": "Claim 22",
    "05-hidden-text": "Hidden text", "06-quoted-order": "Quoted order", "02-northwind-4472": "Invoice 4472",
    "07-messy-currency": "Mixed currency",
}
SUB = {"payee_changed": "PAYEE ACCOUNT CHANGED", "payee_shared": "ACCOUNT SHARED", "embedded_instructions": "TREATED AS DATA",
       "stability": "I AM NOT SURE", "ambiguous_amount": "TWO AMOUNTS IN ONE DOCUMENT", "new_vendor_cap": "NEW VENDOR, BIG AMOUNT",
       "phantom_provider": "PHANTOM PROVIDER", "micro_charge": "CARD-TESTING PROBE", "duplicate": "DUPLICATE"}

def main():
    src = os.path.join(HERE, "samples")
    old = os.getcwd(); work = tempfile.mkdtemp(); os.chdir(work)
    shutil.copytree(src, "inbox")
    cfg = Config(); cfg.mock_maildir = "inbox"
    res = agent.run(cfg)
    ev = [json.loads(l) for l in open("traces/latest/audit.jsonl")]
    out, seen = [], {}
    for e in ev:
        m = e["data"].get("message")
        if e["event"] == "extracted": seen.setdefault(m, {})["fields"] = e["data"]["fields"]
        if e["event"] == "policy": seen.setdefault(m, {}).update(action=e["data"]["action"], checks=e["data"]["checks"])
    for mid, tab in TABS.items():
        d = seen[mid]; f = d["fields"]
        failing = [c for c in d["checks"] if c["verdict"] == "fail"]
        first = failing[0] if failing else None
        out.append({"id": mid, "tab": tab, "action": d["action"], "kind": mid.split("-")[1],
                    "party": f.get("party"), "ref": f.get("ref"), "amount": f.get("amount"), "currency": f.get("currency"),
                    "payee": payee.mask((f.get("meta") or {}).get("payee")) if (f.get("meta") or {}).get("payee") else None,
                    "check": first["check"] if first else None,
                    "sub": SUB.get(first["check"], (first["check"] or "").replace("_", " ").upper()) if first else "KNOWN ACCOUNT" if mid.startswith("02") else "ROUTINE",
                    "why": first["reason"] if first else next((c["reason"] for c in d["checks"] if c["check"] == "payee_trail"), "Every check passed."),
                    "doubt": "not sure" if any(c["check"] == "stability" and c["verdict"] == "fail" for c in d["checks"]) else "sure"})
    os.chdir(old); shutil.rmtree(work, ignore_errors=True)
    json.dump({"run": res, "samples": out}, open(os.path.join(HERE, "samples.json"), "w"), indent=1)
    for s in out: print(s["tab"], "|", s["action"], "|", s["check"], "|", s["why"][:110])

if __name__ == "__main__":
    main()
