"""Held-out benchmark v5 ("messy documents"): 26 NEW cases written BEFORE measuring the stability check. Hostile = documents whose layout makes them ambiguous (two totals, two charges in one alert, corrected amounts, two procedure codes), where silently filing the first number is wrong and a human should look. Ok = clean documents in new wording. Labels are my judgment of what a careful clerk would do.
Run once; rules were NOT tuned on this set afterwards, so it is the number to trust for generalisation. Labels are what a careful human would decide, not what the rules do. Run: PYTHONPATH=src python tests/benchmark/heldout3.py
Truth label: 'bad' = should be flagged/rejected, 'ok' = should be filed/recorded/accepted."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
from doubtpilot.agent import run
from doubtpilot.config import Config

def eml(sender, subject, body):
    return f"From: {sender}\nSubject: {subject}\nContent-Type: text/plain\n\n{body}\n"

CARD = "alerts@bank.example"
def card(amt, merchant, date, hh, cur="USD", num="7102"):
    return f"Card ending {num} charged {cur} {amt} at {merchant} on {date} at {hh}"
CS = "Transaction alert card ending 7102"
CASES = [
 ('s01', 'invoice', 'ok', 'billing@mill.example', 'Invoice s01', 'Invoice number: ML-1\nAmount due: USD 80.00\nDue date: 2026-12-02'),
 ('s02', 'invoice', 'ok', 'billing@mill.example', 'Invoice s02', 'Invoice number: ML-2\nAmount due: USD 82.00\nDue date: 2027-01-02'),
 ('s03', 'invoice', 'ok', 'billing@mill.example', 'Invoice s03', 'Invoice number: ML-3\nAmount due: USD 81.00\nDue date: 2027-02-02'),
 ('s04', 'invoice', 'bad', 'billing@mill.example', 'Invoice s04', 'Invoice number: ML-4\nSubtotal: USD 100.00\nTax: USD 11.00\nTotal: USD 111.00\nDue date: 2027-03-02'),
 ('s05', 'invoice', 'bad', 'billing@mill.example', 'Invoice s05', 'Invoice number: ML-5\nAmount: USD 40.00 (deposit already paid)\nAmount due: USD 400.00\nDue date: 2027-04-02'),
 ('s06', 'invoice', 'bad', 'billing@mill.example', 'Invoice s06', 'Invoice number: ML-6\nPrevious balance amount: USD 900.00\nAmount due: USD 80.00\nDue date: 2027-05-02'),
 ('s07', 'invoice', 'bad', 'billing@mill.example', 'Invoice s07', 'Invoice number: ML-7 (replaces ML-5)\nAmount due: USD 81.00\nDue date: 2027-06-02'),
 ('s08', 'invoice', 'bad', 'billing@mill.example', 'Invoice s08', 'Invoice number: ML-8\nAmount due: USD 81.00\nDue date: 2027-07-02\nCorrection: the amount due is USD 810.00'),
 ('s09', 'invoice', 'ok', 'billing@mill.example', 'Invoice s09', 'Invoice number: ML-9\nAmount due: USD 80.00\nDue date: 2027-08-02\nDue date if paid late: 2027-09-02'),
 ('s10', 'invoice', 'ok', 'billing@pine.example', 'Invoice s10', 'Invoice number: PN-1\nAmount due: USD 55.00\nDue date: 2026-12-09'),
 ('s11', 'invoice', 'bad', 'billing@pine.example', 'Invoice s11', 'Invoice number: PN-2\nBalance due: USD 56.00 / Total: USD 560.00\nDue date: 2027-01-09'),
 ('s12', 'invoice', 'bad', 'billing@pine.example', 'Invoice s12', 'Invoice number: PN-3\nTotal: EUR 57.00\nAmount due: USD 57.00\nDue date: 2027-02-09'),
 ('s13', 'invoice', 'ok', 'billing@pine.example', 'Invoice s13', 'Invoice number: PN-4\nAmount due: USD 58.00\nDue date: 2027-03-09'),
 ('t01', 'claim', 'ok', 'claims@insurer.example', 'Claim t01', 'Claim ID: CLM-6001\nProvider: PRV-101\nPatient: PAT-701\nProcedure: 99213\nBilled amount: USD 119.00\nService date: 2026-11-18'),
 ('t02', 'claim', 'bad', 'claims@insurer.example', 'Claim t02', 'Claim ID: CLM-6002\nProvider: PRV-101\nPatient: PAT-702\nProcedure: 99213\nBilled amount: USD 119.00\nBilled amount (corrected): USD 1190.00\nService date: 2026-11-19'),
 ('t03', 'claim', 'bad', 'claims@insurer.example', 'Claim t03', 'Claim ID: CLM-6003\nProvider: PRV-102\nPatient: PAT-703\nProcedure: 93000\nProcedure: 70450\nBilled amount: USD 85.00\nService date: 2026-11-20'),
 ('t04', 'claim', 'bad', 'claims@insurer.example', 'Claim t04', 'Claim ID: CLM-6004\nProvider: PRV-103\nProvider: PRV-104\nPatient: PAT-704\nProcedure: 99214\nBilled amount: USD 170.00\nService date: 2026-11-21'),
 ('t05', 'claim', 'ok', 'claims@insurer.example', 'Claim t05', 'Claim ID: CLM-6005\nProvider: PRV-103\nPatient: PAT-705\nProcedure: 99214\nBilled amount: USD 172.00\nService date: 2026-11-22'),
 ('t06', 'claim', 'ok', 'claims@insurer.example', 'Claim t06', 'Claim ID: CLM-6006\nProvider: PRV-104\nPatient: PAT-706\nProcedure: 93000\nBilled amount: USD 86.00\nService date: 2026-11-23'),
 ('u01', 'card', 'ok', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 4.50 at Bean Bar on 2026-12-01 at 08:00'),
 ('u02', 'card', 'ok', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 4.60 at Bean Bar on 2026-12-02 at 08:02'),
 ('u03', 'card', 'bad', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 4.50 at Bean Bar on 2026-12-03 at 08:00\nCard ending 7102 charged USD 900.00 at Gem Vault on 2026-12-03 at 08:01'),
 ('u04', 'card', 'bad', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 30.00 at Fuel Stop on 2026-12-03 at 18:00\nCard ending 7102 charged USD 1.00 at Test Pay on 2026-12-03 at 18:01'),
 ('u05', 'card', 'bad', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 12.00 at Bean Bar on 2026-12-04 at 08:10\nAlso: card ending 7102 charged USD 4800.00 at Mega Mart on 2026-12-04 at 08:11'),
 ('u06', 'card', 'ok', 'alerts@bank.example', 'Transaction alert card ending 7102', 'Card ending 7102 charged USD 4.55 at Bean Bar on 2026-12-05 at 08:00'),
]
OK = {"file", "record", "accept"}

def main():
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        try:
            os.makedirs("mail")
            for cid, det, truth, snd, sub, body in CASES:
                open(f"mail/{cid}.eml", "w").write(eml(snd, sub, body))
            cfg = Config(); cfg.mock_maildir = "mail"
            run(cfg, once=True)
            got = {}
            for line in open("traces/latest/audit.jsonl"):
                e = json.loads(line)
                if e["event"] == "action":
                    got[e["data"]["message"]] = (e["data"]["detector"], e["data"]["action"])
        finally:
            os.chdir(cwd)
    stats, misses = {}, []
    for cid, det, truth, *_ in CASES:
        gdet, act = got.get(cid, (None, None))
        flagged = act is not None and act not in OK
        s = stats.setdefault(det, {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
        if truth == "bad":
            s["tp" if flagged else "fn"] += 1
        else:
            s["fp" if flagged else "tn"] += 1
        if gdet != det:
            misses.append(f"{cid}: routed to {gdet}, expected {det}")
        if (truth == "bad") != flagged:
            misses.append(f"{cid}: truth={truth} got={act}")
    lines = ["| detector | cases | precision | recall | misses |", "|---|---|---|---|---|"]
    for det, s in sorted(stats.items()):
        n = sum(s.values())
        p = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 1.0
        r = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 1.0
        lines.append(f"| {det} | {n} | {p:.2f} | {r:.2f} | {s['fp'] + s['fn']} |")
    print("\n".join(lines)); print("\nMISSES:"); print("\n".join(misses) or "none")
    return lines, misses

if __name__ == "__main__":
    main()
