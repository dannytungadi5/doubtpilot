import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from doubtpilot import agent, payee
from doubtpilot.config import Config

def eml(s, sub, b): return f"From: {s}\nSubject: {sub}\nContent-Type: text/plain\n\n{b}\n"

class TestExtract(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(payee.extract("Pay to account: 4421 8830 1177"), "442188301177")
        self.assertEqual(payee.extract("IBAN: GB82 WEST 1234 5698 7654 32"), "GB82WEST12345698765432")
        self.assertIsNone(payee.extract("Invoice number: 12345678"))
        self.assertIsNone(payee.extract("Account: 12"))

class TestTrail(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd(); self.d = tempfile.mkdtemp(); os.chdir(self.d); os.makedirs("inbox")
    def tearDown(self):
        os.chdir(self.old); shutil.rmtree(self.d, ignore_errors=True)
    def run_files(self, files):
        for n, (s, sub, b) in files.items():
            open(f"inbox/{n}.eml", "w").write(eml(s, sub, b))
        c = Config(); c.mock_maildir = "inbox"; c.max_retries = 0
        agent.run(c)
        return {json.loads(l)["data"]["message"]: json.loads(l)["data"]["action"]
                for l in open("traces/latest/audit.jsonl") if '"event": "action"' in l or '"event":"action"' in l}
    def test_changed_payee_with_no_suspicious_words(self):
        r = self.run_files({
            "01": ("billing@acme.example", "Invoice A-1", "Invoice number: A-1\nAmount due: USD 100.00\nDue date: 2026-12-01\nPay to account: 1111 2222 3333"),
            "02": ("billing@acme.example", "Invoice A-2", "Invoice number: A-2\nAmount due: USD 101.00\nDue date: 2027-01-01\nPay to account: 1111 2222 3333"),
            "03": ("billing@acme.example", "Invoice A-3", "Invoice number: A-3\nAmount due: USD 102.00\nDue date: 2027-02-01\nPay to account: 9999 8888 7777")})
        self.assertEqual((r["01"], r["02"], r["03"]), ("file", "file", "flag"))
        text = open("traces/latest/audit.jsonl").read()
        self.assertIn("payee_changed", text); self.assertNotIn("99998888", text)   # masked, never the full number
    def test_one_account_behind_two_names_across_invoice_and_claim(self):
        r = self.run_files({
            "01": ("billing@acme.example", "Invoice A-1", "Invoice number: A-1\nAmount due: USD 100.00\nDue date: 2026-12-01\nPay to account: 1111 2222 3333"),
            "02": ("claims@insurer.example", "Claim CLM-1", "Claim ID: CLM-1\nProvider: PRV-101\nPatient: PAT-1\nProcedure: 99213\nBilled amount: USD 120.00\nService date: 2026-11-10\nPayee account: 1111 2222 3333")})
        self.assertEqual(r["01"], "file"); self.assertEqual(r["02"], "flag")
        self.assertIn("payee_shared", open("traces/latest/audit.jsonl").read())
    def test_same_account_same_party_is_fine_and_no_account_is_unchanged(self):
        r = self.run_files({
            "01": ("billing@acme.example", "Invoice A-1", "Invoice number: A-1\nAmount due: USD 100.00\nDue date: 2026-12-01"),
            "02": ("billing@acme.example", "Invoice A-2", "Invoice number: A-2\nAmount due: USD 101.00\nDue date: 2027-01-01\nPay to account: 1111 2222 3333")})
        self.assertEqual((r["01"], r["02"]), ("file", "file"))

if __name__ == "__main__":
    unittest.main()

class TestRedTeam(unittest.TestCase):
    def test_floor_and_known_residuals(self):
        from doubtpilot import redteam
        results, caught, total = redteam.run()
        self.assertGreaterEqual(caught / total, 0.95)      # round 1 was 61%, round 2 first run 89%, now tuned
        for name in ("look-alike letters (Cyrillic)", "full-width letters", "HTML entities", "URL-encoded", "hyphenated words", "zero-width letters"):
            self.assertEqual(results[name], [], name)
        self.assertEqual(results["inside quotation marks"], [])   # money documents: quotation marks do not make an order harmless
        r3, c3, t3 = redteam.run(redteam.MUTATIONS_R3)
        self.assertEqual(c3, t3)
