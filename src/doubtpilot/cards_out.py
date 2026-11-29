"""Evidence cards: one short file per flagged or rejected document, so a human decides in seconds."""
from pathlib import Path
from .trapscan import redact

def write(run_dir, msg, kind, fields, checks, history, action, explanation=None):
    d = Path(run_dir) / "cards"
    d.mkdir(parents=True, exist_ok=True)
    failed = [c for c in checks if c["verdict"] == "fail"]
    comp = [h for h in history if h.get("party") == fields.get("party")][:3]
    lines = [f"# {action.upper()}: {msg.id}", "",
             f"- Detector: {kind}", f"- From: {redact(msg.sender)}",
             f"- Party: {fields.get('party')}  Amount: {fields.get('amount')} {fields.get('currency') or ''}",
             f"- Reference: {fields.get('ref')}", "", "## Why", ""]
    lines += [f"- {c['check']}: {redact(c['reason'])}" for c in failed] or ["- (no failing check recorded)"]
    lines += ["", "## Compared against", ""]
    lines += [f"- {h['ref']}  {h['amount']}  {h['status']}" for h in comp] or ["- no prior records for this party"]
    if explanation:
        lines += ["", "## Plain-language note (AI-written, advisory; the checks above are the record)", "", explanation]
    lines += ["", "## Suggested human step", "",
              {"flag": "Review the source message yourself. DoubtPilot did nothing beyond recording it.",
               "reject": "Nothing to do. The document was a duplicate or blocked; it was not filed."}[action], ""]
    (d / f"{msg.id}.md").write_text("\n".join(lines))
