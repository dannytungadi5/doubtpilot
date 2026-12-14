"""Replay the audit log: verify the hash chain, then tell the story of each decision."""
import json, os, sys
from .audit import AuditLog, MissingKey, key_from_env


def replay(path="traces/latest/audit.jsonl", message=None, key_file=None):
    """Verify the chain and replay decisions. Returns True when the chain verifies.

    The signing key is generated at run time inside the run folder and is never committed, so a log copied out of its
    run folder cannot be verified unless you pass its key (`--key-file`) or set `DOUBTPILOT_AUDIT_KEY`."""
    key = None
    if key_file:
        key = bytes.fromhex(open(key_file).read().strip())
    try:
        log = AuditLog(path, create_key=False, key=key)
    except MissingKey as e:
        print(f"cannot verify: {e}. "
              f"Point --key-file at the run's audit.jsonl.key, or set DOUBTPILOT_AUDIT_KEY to its hex key.")
        return False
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
    args = sys.argv[1:]
    sys.exit(0 if replay(args[0] if args else "traces/latest/audit.jsonl") else 1)
