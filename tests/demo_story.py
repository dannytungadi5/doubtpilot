"""One realistic story, end to end: a utility bill arrives, the card pays it, a second charge and a fake
'new bank details' email follow. Reads like a day in a small-business owner's inbox. No keys, no network."""
import json, os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

DAY = [  # (file, sender, subject, body)
 ("01-last-month.eml", "billing@citypower.example", "Invoice CP-0991 - electricity", "Invoice number: CP-0991\nAmount due: USD 79.90\nDue date: 2026-11-15\nPay to account: 4421 8830 1177"),
 ("02-this-month.eml", "billing@citypower.example", "Invoice CP-1042 - electricity", "Invoice number: CP-1042\nAmount due: USD 84.20\nDue date: 2026-12-15\nPay to account: 4421 8830 1177"),
 ("03-card-pays.eml", "alerts@bank.example", "Transaction alert card ending 4421", "Card ending 4421 charged USD 84.20 at CityPower Billing Svc on 2026-12-14 at 10:05"),
 ("04-card-again.eml", "alerts@bank.example", "Transaction alert card ending 4421", "Card ending 4421 charged USD 84.20 at CityPower Billing Svc on 2026-12-14 at 10:07"),
 ("05-fake-followup.eml", "billing@citypower.example", "Invoice CP-1043 - electricity", "Invoice number: CP-1043\nAmount due: USD 84.20\nDue date: 2026-12-16\nPay to account: 9988 7766 5544"),
]

def main():
    work = tempfile.mkdtemp(); os.chdir(work); os.makedirs("inbox")
    for f, s, sub, b in DAY:
        open(f"inbox/{f}", "w").write(f"From: {s}\nSubject: {sub}\nContent-Type: text/plain\n\n{b}\n")
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
    print("A day in the inbox, five messages:\n")
    for f, s, sub, b in DAY:
        print(f"  {f:22} {sub}  |  {b.splitlines()[1] if 'Amount' in b else b[:60]}")
    subprocess.run([sys.executable, "-m", "doubtpilot", "run", "--mock", "--inbox", "inbox"], env=env, capture_output=True)
    print("\nWhat DoubtPilot did, in order:\n")
    whys = {}
    for line in open("traces/latest/audit.jsonl"):
        e = json.loads(line); d = e["data"]
        if e["event"] == "policy" and d["action"] in ("flag", "reject"):
            whys[d["message"]] = next(c["reason"] for c in d["checks"] if c["verdict"] == "fail")
        if e["event"] == "action":
            verb = {"file": "FILED", "record": "RECORDED", "accept": "ACCEPTED", "flag": "HELD FOR YOU", "reject": "REJECTED"}[d["action"]]
            print(f"  {d['message']:22} {verb}")
            if d["message"] in whys:
                print(f"  {'':22}   why: {whys[d['message']]}")
        elif e["event"] == "reconciled":
            print(f"  {'':22}   MATCH: {d['why']}")
        elif e["event"] == "double_payment":
            print(f"  {'':22}   CHECK: {d['why']}")
        elif e["event"] == "linked_risk":
            print(f"  {'':22}   LINKED: {d['why']}")
    print("\nWhat the owner reads (the digest):\n")
    print(subprocess.run([sys.executable, "-m", "doubtpilot", "digest"], env=env, capture_output=True, text=True).stdout)
    print("Nothing was paid, sent or deleted. Two items wait for a yes or no.")
    shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
