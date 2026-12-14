"""Daily digest: what came in, what was handled, what needs a human. Built from the audit log, so it
can be regenerated at any time with `doubtpilot digest`."""
import json, time
from pathlib import Path
from . import atomic
from .approvals import Approvals

def build(run_dir="traces/latest", budget=None, state=None):
    run_dir = Path(run_dir)
    story, events = {}, []
    log = run_dir / "audit.jsonl"
    if log.exists():
        for line in log.read_text().splitlines():
            e = json.loads(line)
            d = e["data"]
            if d.get("message"):
                story.setdefault(d["message"], {}).setdefault(e["event"], d)
            events.append(e)
    handled, held, rejected, quarantined, lines_flag = {}, [], [], [], []
    for mid, s in story.items():
        act = s.get("action", {}).get("action")
        det = s.get("action", {}).get("detector") or s.get("extracted", {}).get("detector", "?")
        if "quarantined" in s:
            quarantined.append((mid, s["quarantined"].get("error", "")))
        elif act in ("file", "record", "accept"):
            handled[det] = handled.get(det, 0) + 1
        elif act in ("flag", "reject"):
            f = s.get("extracted", {}).get("fields", {})
            why = "; ".join(c["reason"] for c in s.get("policy", {}).get("checks", []) if c["verdict"] == "fail") or "see card"
            (held if act == "flag" else rejected).append((mid, det, f.get("party"), f.get("amount"), why))
    unavailable = [(e["data"].get("message"), c["reason"])
                   for e in events if e["event"] == "policy"
                   for c in e["data"].get("checks", []) if c.get("check") == "second_opinion_unavailable"]
    pend = Approvals(run_dir).pending()
    decisions = [e["data"] for e in events if e["event"] in ("human_decision", "approval_timeout")]
    links = sorted({e["data"]["why"] for e in events if e["event"] == "linked_risk"})
    reconciled = sorted({e["data"]["why"] for e in events if e["event"] == "reconciled"})
    doubles = sorted({e["data"]["why"] for e in events if e["event"] == "double_payment"})
    retried = sum(1 for e in events if e["event"] == "retry")
    out = [f"# DoubtPilot digest", "", f"_{time.strftime('%Y-%m-%d %H:%M')}" + (f" - agent state: {state}" if state else "") + "_", ""]
    total = len(story)
    out += [f"**{total} documents seen.** {sum(handled.values())} handled on their own, "
            f"{len(held)} held for a human, {len(rejected)} rejected, {len(quarantined)} quarantined.", ""]
    out += [f"## Needs you ({len(pend)})", ""]
    out += [f"- `{p['id']}`: {p['summary']}. Why: {p['reason']}\n  - `python3 -m doubtpilot approve {p['id']}` or `python3 -m doubtpilot reject {p['id']}`" for p in pend] \
        or ["- Nothing waiting."]
    if decisions:
        out += ["", "## Decided"]
        out += [f"- {d['id']}: {d['verdict']} ({d.get('source', 'human')})" for d in decisions]
    out += ["", "## Handled automatically", ""]
    out += [f"- {k}: {v}" for k, v in sorted(handled.items())] or ["- none yet"]
    if held or rejected:
        out += ["", "## Held or rejected, and why", ""]
        out += [f"- {m} ({d}, {p}, {a}): HELD. {w}" for m, d, p, a, w in held]
        out += [f"- {m} ({d}, {p}, {a}): REJECTED. {w}" for m, d, p, a, w in rejected]
    if unavailable:
        # One line plus a few examples: the per-document detail belongs on that document's card, not in every digest.
        names = ", ".join(str(m or "?") for m, _r in unavailable[:3])
        out += ["", "## Second opinion did not run", "",
                f"- {len(unavailable)} document(s): the rules decided them alone because the second opinion did not run. "
                "Nothing was cleared by a model. Check the model key, quota and connection if this keeps happening.",
                f"- cause: {unavailable[0][1]}",
                f"- examples: {names}" + (f", and {len(unavailable) - 3} more" if len(unavailable) > 3 else "")]
    if links:
        out += ["", "## Linked risks", ""] + [f"- {l}" for l in links]
    if reconciled or doubles:
        out += ["", "## Reconciliation (invoice vs card)", ""] + [f"- PAID: {r}" for r in reconciled] + [f"- CHECK: {r}" for r in doubles]
    if quarantined or retried:
        out += ["", "## Reliability", ""]
        out += [f"- {retried} retry attempt(s) after a failed step."] if retried else []
        out += [f"- QUARANTINED {m}: {e}" for m, e in quarantined]
    if budget:
        out += ["", "## Budget this run", ""] + [f"- {k}: {v}" for k, v in budget.items()]
    return "\n".join(out) + "\n"

def write(run_dir="traces/latest", budget=None, state=None):
    text = build(run_dir, budget, state)
    atomic.write_text(Path(run_dir, "digest.md"), text)      # a reader never sees a half-written digest
    return text
