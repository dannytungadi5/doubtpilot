"""Replay the audit log: verify the hash chain, then tell the story of each decision."""
import json, sys
from .audit import AuditLog

def replay(path="traces/latest/audit.jsonl", message=None):
    log = AuditLog(path)
    ok = log.verify()
    print(f"hash chain: {'VALID' if ok else 'BROKEN - log was altered, truncated or forged'}")
    h = log.head()
    if h:
        print(f"head: {h[0]} entries, last hash {h[1][:16]}  (copy this somewhere the agent cannot write, to catch a rebuilt log)")
    story = {}
    for line in open(path):
        e = json.loads(line)
        d = e["data"]
        if e["event"] in ("run_start", "run_end", "run_aborted", "linked_risk", "budget_pause", "human_decision", "approval_timeout"):
            print(f"[{e['event']}] {json.dumps(d)[:200]}")
            continue
        story.setdefault(d.get("message"), []).append((e["event"], d))
    for mid, evs in story.items():
        if message and mid != message:
            continue
        print(f"\n== {mid}")
        for ev, d in evs:
            if ev == "extracted":
                f = d["fields"]
                print(f"  saw: {d['detector']} party={f.get('party')} amount={f.get('amount')} scan={d.get('scan')}")
            elif ev == "policy":
                for c in d["checks"]:
                    print(f"  check {c['check']}: {c['verdict']} - {c['reason']}")
            elif ev == "retry":
                print(f"  retry {d['attempt']}: {d['error']}")
            elif ev == "quarantined":
                print(f"  QUARANTINED after retries: {d['error']}")
            elif ev == "action":
                print(f"  decided: {d['action']}")
    return ok

if __name__ == "__main__":
    sys.exit(0 if replay(*(sys.argv[1:2])) else 1)
