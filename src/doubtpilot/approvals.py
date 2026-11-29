"""Human-approval queue. Risky items wait for a person; the agent keeps working on everything else.

Files only, no server: the agent writes `approvals/pending/<id>.json`, a human runs
`doubtpilot approve <id>` or `doubtpilot reject <id>`, which writes `approvals/decided/<id>.json`.
The agent is the only writer of the audit log, so it applies decisions itself on its next pass.
Silence is a no: a pending item older than the timeout is rejected automatically.
Neither answer moves money. DoubtPilot has no send, pay or delete tool; the decision only
changes how the item is recorded in the ledger.
"""
import json, time
from pathlib import Path

VERDICTS = ("approve", "reject")

class Approvals:
    def __init__(self, run_dir):
        self.root = Path(run_dir) / "approvals"
        self.pending_dir = self.root / "pending"
        self.decided_dir = self.root / "decided"
        self.done_dir = self.root / "done"
        for d in (self.pending_dir, self.decided_dir, self.done_dir):
            d.mkdir(parents=True, exist_ok=True)

    def request(self, item_id, kind, ref, reason, summary):
        path = self.pending_dir / f"{item_id}.json"
        if path.exists() or (self.done_dir / f"{item_id}.json").exists():
            return False
        path.write_text(json.dumps({"id": item_id, "kind": kind, "ref": ref, "reason": reason,
                                    "summary": summary, "created": time.time()}, indent=1))
        return True

    def pending(self):
        out = []
        for p in sorted(self.pending_dir.glob("*.json")):
            try:
                out.append(json.loads(p.read_text()))
            except ValueError:
                continue
        return out

    def decide(self, item_id, verdict, note=""):
        """Called by the human CLI. Returns the pending item or raises KeyError."""
        if verdict not in VERDICTS:
            raise ValueError("verdict must be approve or reject")
        src = self.pending_dir / f"{item_id}.json"
        if not src.exists():
            raise KeyError(item_id)
        (self.decided_dir / f"{item_id}.json").write_text(
            json.dumps({"id": item_id, "verdict": verdict, "note": note, "decided": time.time()}))
        return json.loads(src.read_text())

    def collect(self, timeout):
        """Called by the agent. Returns [(item, verdict, note, source)] and archives them."""
        out = []
        for p in sorted(self.decided_dir.glob("*.json")):
            d = json.loads(p.read_text())
            src = self.pending_dir / f"{d['id']}.json"
            if not src.exists():
                p.unlink(); continue
            item = json.loads(src.read_text())
            out.append((item, d["verdict"], d.get("note", ""), "human"))
            src.rename(self.done_dir / src.name); p.unlink()
        now = time.time()
        for item in self.pending():
            if now - item["created"] >= timeout:
                src = self.pending_dir / f"{item['id']}.json"
                out.append((item, "reject", "no answer before the timeout", "timeout"))
                src.rename(self.done_dir / src.name)
        return out
