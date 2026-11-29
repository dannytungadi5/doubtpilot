import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from doubtpilot import agent, ledger, payee, selftest, stability
from doubtpilot.config import Config
from doubtpilot.mailbox import Message

PN = Message("m", "billing@pine.example", "Invoice PN-9", "Invoice number: PN-9\nTotal: EUR 57.00\nAmount due: USD 57.00\nDue date: 2027-02-09", [])
OKM = Message("m", "billing@pine.example", "Invoice PN-10", "Invoice number: PN-10\nAmount due: USD 58.00\nDue date: 2027-03-09", [])

class T(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd(); self.d = tempfile.mkdtemp(); os.chdir(self.d)
    def tearDown(self):
        os.chdir(self.old); shutil.rmtree(self.d, ignore_errors=True)
    def test_doubt_on_layout_dependent_reading_and_calm_on_clean(self):
        led, cfg = ledger.Ledger(), Config()
        self.assertTrue(stability.doubt(PN, led, cfg)[0])      # which currency? depends on line order
        self.assertFalse(stability.doubt(OKM, led, cfg)[0])
    def run_one(self, msg, **kw):
        os.makedirs("inbox", exist_ok=True)
        open("inbox/a.eml", "w").write(f"From: {msg.sender}\nSubject: {msg.subject}\n\n{msg.body}\n")
        c = Config(); c.mock_maildir = "inbox"
        for k, v in kw.items(): setattr(c, k, v)
        agent.run(c)
        return [json.loads(l)["data"]["action"] for l in open("traces/latest/audit.jsonl") if '"event": "action"' in l][-1]
    def test_doubt_holds_what_rules_would_file(self):
        self.assertEqual(self.run_one(PN, stability=False, seatbelt=False), "file")
        shutil.rmtree("traces"); shutil.rmtree("ledger"); shutil.rmtree("inbox")
        self.assertEqual(self.run_one(PN), "flag")
    def test_seatbelt_passes_and_fails_closed(self):
        self.assertEqual(selftest.failures(selftest.run()), [])
        real = payee.check; payee.check = lambda *a: []
        try:
            r = agent.run(self._cfg())
        finally:
            payee.check = real
        self.assertTrue(r["refused"]); self.assertEqual(r["broken"], ["payee guard"])
    def _cfg(self):
        os.makedirs("inbox", exist_ok=True); c = Config(); c.mock_maildir = "inbox"; return c

if __name__ == "__main__":
    unittest.main()
