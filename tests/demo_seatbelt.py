"""Seatbelt demo: the agent tests its own guards before every run. Then we break one on purpose and watch it refuse to start."""
import json, os, shutil, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
from doubtpilot import agent, payee
from doubtpilot.config import Config

def show():
    for line in open("traces/latest/audit.jsonl"):
        e = json.loads(line)
        if e["event"] == "seatbelt":
            for c in e["data"]["results"]:
                print(f"   {'OK    ' if c['ok'] else 'BROKEN'} {c['guard']}: {c['detail']}")
        if e["event"] == "run_refused":
            print("   REFUSED TO START. Broken guard:", ", ".join(e["data"]["broken"]))

def main():
    old = os.getcwd(); work = tempfile.mkdtemp(); os.chdir(work); os.makedirs("inbox")
    open("inbox/a.eml", "w").write("From: billing@acme.example\nSubject: Invoice A-1\n\nInvoice number: A-1\nAmount due: USD 50.00\nDue date: 2027-01-01\n")
    cfg = Config(); cfg.mock_maildir = "inbox"
    print("1) Normal start: the agent tests its own guards first.\n")
    r = agent.run(cfg)
    show()
    print("\n   result:", r)
    print("\n2) Now we break the payee guard on purpose (it stops reacting) and start again.\n")
    real = payee.check
    payee.check = lambda led, fields, kind: []
    shutil.rmtree("traces", ignore_errors=True); shutil.rmtree("ledger", ignore_errors=True)
    r = agent.run(cfg)
    payee.check = real
    show()
    print("\n   result:", r)
    print("\nThe agent refused to touch a single document because one of its own guards was broken. Fail closed.")
    os.chdir(old); shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
