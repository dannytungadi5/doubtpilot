"""Live monitoring: the dashboard is rewritten after every step (open it while the agent runs)."""
import html, time
from pathlib import Path

class Monitor:
    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.steps, self.cost, self.state = [], 0.0, "RUNNING"
        self.tally = {"processed": 0, "ok": 0, "flagged": 0, "rejected": 0, "quarantined": 0}
        self.pending, self.budget = 0, {}
        self.current = "starting"

    def step(self, label: str, detail: str = "", cost: float = 0.0):
        self.steps.append({"t": time.strftime("%H:%M:%S"), "label": label, "detail": detail})
        self.cost += cost
        self.current = f"{label}: {detail}"[:140]
        if label == "ledger_write":
            self.tally["processed"] += 1
            self.tally["flagged" if detail.endswith("flagged") else "ok"] += 1
        elif label == "rejected":
            self.tally["processed"] += 1; self.tally["rejected"] += 1
        elif label == "quarantined":
            self.tally["processed"] += 1; self.tally["quarantined"] += 1
        if label == "budget_pause": self.state = "PAUSED (budget)"
        if label == "run_aborted": self.state = "STOPPED (kill switch)"
        if label == "run_end": self.state = "DONE"
        self.render()

    def render(self):
        def cls(s):
            d = s["detail"]
            return "bad" if (d.startswith("fail") or s["label"] in ("rejected", "run_aborted", "linked_risk", "double_payment", "quarantined", "budget_pause", "retry")) else \
                   "ok" if d.startswith("pass") else ""
        rows = "".join(
            f"<tr class='{cls(s)}'><td>{html.escape(s['t'])}</td><td>{html.escape(s['label'])}</td>"
            f"<td>{html.escape(s['detail'][:300])}</td></tr>" for s in reversed(self.steps[-150:]))
        t = self.tally
        page = f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="1">
<title>DoubtPilot live</title><style>
body{{font:14px system-ui;margin:1.5em;background:#fafafa;color:#222}}
.k{{display:inline-block;margin:0 10px 10px 0;padding:8px 14px;border-radius:8px;background:#fff;border:1px solid #ddd}}
.state{{font-weight:700}} td{{padding:3px 10px;border-bottom:1px solid #eee;vertical-align:top}}
tr.bad td{{background:#fdecec}} tr.ok td{{color:#2a7a3b}} h1{{margin:0 0 .6em}}
</style><h1>DoubtPilot - live run</h1>
<div class="k state">State: {html.escape(self.state)}</div>
<div class="k">Processed: {t['processed']}</div><div class="k">Filed/recorded: {t['ok']}</div>
<div class="k">Flagged: {t['flagged']}</div><div class="k">Rejected: {t['rejected']}</div>
<div class="k">Quarantined: {t['quarantined']}</div><div class="k">Waiting for you: {self.pending}</div>
<div class="k">Budget: {html.escape(' '.join(f'{k} {v}' for k, v in self.budget.items()) or 'n/a')}</div><div class="k">Steps: {len(self.steps)}</div><div class="k">LLM cost so far: ${self.cost:.4f}</div>
<div class="k">Kill switch: create file STOP in {html.escape(str(self.run_dir))}/ or send SIGTERM</div>
<p><b>Now:</b> {html.escape(self.current)} &middot; updated {time.strftime('%H:%M:%S')}</p>
<table><tr><th>time</th><th>step</th><th>detail</th></tr>{rows}</table>"""
        (self.run_dir / "dashboard.html").write_text(page)

    def digest(self, lines: list):
        (self.run_dir / "digest.md").write_text("# DoubtPilot digest\n\n" + "\n".join(lines) + "\n")
