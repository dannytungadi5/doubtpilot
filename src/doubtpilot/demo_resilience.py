"""Unattended resilience demo (about 40 seconds, no keyboard):
a supervised agent survives a crash, a flaky step and a poisoned file; a human answers one held item;
then a budget cap pauses a second run. Runs in a temp folder, so your own ledger is untouched."""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from .seed import seed

PKG = str(Path(__file__).resolve().parents[1])
RUN = "traces/latest"

def say(msg): print(f"\n>>> {msg}", flush=True)

def lg(work, *args, env=None, **kw):
    e = dict(os.environ, PYTHONPATH=PKG, **(env or {}))
    return subprocess.run([sys.executable, "-m", "doubtpilot", *args], cwd=work, env=e, text=True, **kw)

def audit(work):
    p = Path(work, RUN, "audit.jsonl")
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

def main(pause=0.8):
    work = Path(tempfile.mkdtemp(prefix="lg-resilience-"))
    src, inbox = work / "src", work / "inbox"
    inbox.mkdir(); seed(str(src))
    files = sorted(src.glob("*.eml"))
    faults = "10-card-ok:crash,03-internet:transient,04-duplicate:permanent"
    say(f"{len(files)} documents will arrive. Faults are injected: 10-card-ok crashes the whole process, "
        "03-internet fails once, 04-duplicate always fails.")
    env = dict(os.environ, PYTHONPATH=PKG, POLL_INTERVAL="1", FAULT_INJECT=faults)
    sup = subprocess.Popen([sys.executable, "-m", "doubtpilot", "run", "--mock", "--loop", "--supervise", "--inbox", "inbox"],
                           cwd=work, env=env)
    for f in files:
        shutil.copy(f, inbox / f.name); time.sleep(pause / 2)
    deadline = time.time() + 40
    while time.time() < deadline and sum(1 for e in audit(work) if e["event"] in ("action", "quarantined")) < len(files):
        time.sleep(0.5)
    say("all documents handled. Supervisor log (the crash and the restart):")
    print(Path(work, RUN, "supervisor.jsonl").read_text())
    say("Held items waiting for a human:")
    lg(work, "approvals")
    pending = [l.split("  |")[0] for l in subprocess.run([sys.executable, "-m", "doubtpilot", "approvals"], cwd=work,
               env=dict(os.environ, PYTHONPATH=PKG), text=True, capture_output=True).stdout.splitlines() if "|" in l]
    if len(pending) >= 2:
        say(f"human answers: approve {pending[0]}, reject {pending[1]}")
        lg(work, "approve", pending[0], "--note", "checked with the vendor")
        lg(work, "reject", pending[1])
        time.sleep(3)
    Path(work, RUN, "STOP").write_text("stop")
    sup.wait(timeout=20)
    say("agent stopped by the kill switch. Digest:")
    lg(work, "digest")
    say("Replaying the audit chain:")
    lg(work, "replay", "--message", "04-duplicate")
    say("Budget guard: a new run with a cap of 2 messages and 4 new documents")
    Path(work, RUN, "STOP").unlink()
    extra = work / "inbox2"; extra.mkdir()
    for i in range(4):
        (extra / f"doc{i}.txt").write_text(f"Subject: Invoice Z-{i}\n\nInvoice number: Z-{i}\nAmount due: USD 10.00\nDue date: 2026-12-3{i}\n")
    lg(work, "run", "--mock", "--inbox", "inbox2", env={"MAX_MESSAGES_PER_RUN": "2"})
    lg(work, "health")
    shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
