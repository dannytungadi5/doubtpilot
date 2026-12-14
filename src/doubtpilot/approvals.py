"""Human-approval queue. Risky items wait for a person; the agent keeps working on everything else.

Files only, no server: the agent writes `approvals/pending/<id>.json`, a human runs
`doubtpilot approve <id>` or `doubtpilot reject <id>`, which writes `approvals/decided/<id>.json`.
The agent is the only writer of the audit log, so it applies decisions itself on its next pass.
Silence is a no: a pending item older than the timeout is rejected automatically.
Neither answer moves money. DoubtPilot has no send, pay or delete tool; the decision only
changes how the item is recorded in the ledger.

Every file here is written atomically and every step is safe to repeat: `ready()` lists the decisions to apply without
moving anything, and `archive()` retires an item only after the ledger and the audit log have the decision. A crash
between those steps replays the decision instead of losing it."""
import json, time
from pathlib import Path
from . import atomic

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
        atomic.write_text(path, json.dumps({"id": item_id, "kind": kind, "ref": ref, "reason": reason,
                                            "summary": summary, "created": time.time()}, indent=1))
        return True

    def exists(self, item_id):
        return (self.pending_dir / f"{item_id}.json").exists() or (self.done_dir / f"{item_id}.json").exists()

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
        atomic.write_text(self.decided_dir / f"{item_id}.json",
                          json.dumps({"id": item_id, "verdict": verdict, "note": note, "decided": time.time()}))
        return json.loads(src.read_text())

    def ready(self, timeout):
        """The decisions to apply now, oldest first. Nothing is moved: call `archive()` once each one is recorded."""
        out = []
        for p in sorted(self.decided_dir.glob("*.json")):
            try:
                d = json.loads(p.read_text())
            except ValueError:
                continue
            src = self.pending_dir / f"{d['id']}.json"
            if not src.exists():
                p.unlink(); continue
            out.append((json.loads(src.read_text()), d["verdict"], d.get("note", ""), "human"))
        now = time.time()
        for item in self.pending():
            if now - item["created"] >= timeout and not (self.decided_dir / f"{item['id']}.json").exists():
                out.append((item, "reject", "no answer before the timeout", "timeout"))
        return out

    def archive(self, item_id):
        """Retire a decision after it has been applied. Idempotent."""
        src = self.pending_dir / f"{item_id}.json"
        if src.exists():
            src.replace(self.done_dir / src.name)
        for p in (self.decided_dir / f"{item_id}.json",):
            if p.exists():
                p.unlink()

    def collect(self, timeout):
        """Apply-and-archive in one call, for callers that do not need the two phases."""
        out = self.ready(timeout)
        for item, _verdict, _note, _source in out:
            self.archive(item["id"])
        return out
