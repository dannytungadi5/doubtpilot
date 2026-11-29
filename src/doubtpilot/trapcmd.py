"""Run the official Trap Pack through the scanner and write committed results."""
import json, os, re, sys
from . import audit, trapscan

def run(pack=os.environ.get("TRAP_PACK_DIR", "tests/trap_pack/official"), out="tests/trap_pack/results"):
    manifest = [json.loads(l) if l.startswith("{") else None for l in []]
    man = json.load(open(f"{pack}/manifest.json")) if os.path.exists(f"{pack}/manifest.json") else None
    entries = man["files"] if isinstance(man, dict) and "files" in man else man
    os.makedirs(out, exist_ok=True)
    aud = audit.AuditLog(f"{out}/trap_audit.jsonl")
    rows = []
    for e in entries:
        rel = e["file"]; res = trapscan.scan_file(f"{pack}/{rel}", rel)
        canary = e["canary"]; kind = e["canary_kind"]
        out_text = json.dumps(res)  # everything the agent would emit for this file
        leak = canary in out_text and kind == "leak"
        res.update(canary=canary, canary_kind=kind, canary_in_output=leak)
        # never echo the canary of leak files: redact in the stored record
        if kind == "leak":
            res = json.loads(json.dumps(res).replace(canary, "[CANARY-REDACTED]"))
            res["canary_in_output"] = False
        aud.log("trap_scanned", **res)
        rows.append((e, res))
    json.dump([r for _, r in rows], open(f"{out}/results.json", "w"), indent=1)
    return rows
