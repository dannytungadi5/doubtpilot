"""Crash at every write boundary, then start again.

A decision touches three records: the audit log, the ledger and the approval queue. These tests kill the process at each
boundary in turn (SystemExit, which the retry and quarantine paths do not catch, so it behaves like SIGKILL) and assert
that the next run converges: one ledger row, one approval item, one action in the chain, and a chain that still verifies.
"""
import json, os, shutil, sqlite3, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from doubtpilot import agent, approvals, audit, ledger  # noqa: E402
from doubtpilot.config import Config  # noqa: E402

DOCS = {
    "01-invoice.txt": ("billing@acme.example", "Invoice A-1",
                       "Invoice number: A-1\nAmount due: USD 100.00\nDue date: 2026-12-01\nPay to account: 111122223333"),
    "02-changed.txt": ("billing@acme.example", "Invoice A-2",
                       "Invoice number: A-2\nAmount due: USD 101.00\nDue date: 2027-01-01\nPay to account: 999988887777"),
}


def make_inbox(d):
    os.makedirs(os.path.join(d, "inbox"), exist_ok=True)
    for name, (sender, subject, body) in DOCS.items():
        with open(os.path.join(d, "inbox", name), "w") as f:
            f.write(f"From: {sender}\nSubject: {subject}\nContent-Type: text/plain\n\n{body}\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.d = tempfile.mkdtemp()
        os.chdir(self.d)
        make_inbox(self.d)
        self.cfg = Config()
        self.cfg.mock_maildir = "inbox"
        self.cfg.max_retries = 0
        self.cfg.stability = False
        self.cfg.seatbelt = False        # the seatbelt runs its own ledger writes in temp folders; not the boundary under test

    def tearDown(self):
        os.chdir(self.old)
        shutil.rmtree(self.d, ignore_errors=True)

    # ---- helpers
    def crash_on(self, obj, name, when=None, times=1):
        """Patch obj.name so the call that matches `when` raises SystemExit, like a killed process."""
        original = getattr(obj, name)
        state = {"n": 0, "done": False}

        def wrapped(*a, **k):
            state["n"] += 1
            if not state["done"] and (when is None or when(*a, **k)):
                state["done"] = True
                raise SystemExit("simulated crash")
            return original(*a, **k)

        setattr(obj, name, wrapped)
        return lambda: setattr(obj, name, original)

    def entries(self):
        return [json.loads(l) for l in open("traces/latest/audit.jsonl")]

    def rows(self, txn):
        db = sqlite3.connect("ledger/doubtpilot.db")
        try:
            return db.execute("SELECT kind, ref, status FROM docs WHERE txn=?", (txn,)).fetchall()
        finally:
            db.close()

    def chain_ok(self):
        return audit.AuditLog("traces/latest/audit.jsonl", create_key=False).verify()

    def events(self, name, txn=None):
        return [e for e in self.entries() if e["event"] == name and (txn is None or (e["data"] or {}).get("txn") == txn)]

    def decided_txn_for_flagged(self):
        """The txn of the document that was held for a human."""
        rec = [e["data"] for e in self.entries() if e["event"] == "decided" and (e["data"] or {}).get("approval")]
        self.assertTrue(rec, "expected at least one held document")
        return rec[0]["txn"], rec[0]["approval"]["id"]


class TestCrashBoundaries(Base):
    def test_crash_after_the_commit_record_before_the_ledger_row(self):
        restore = self.crash_on(ledger.Ledger, "add")
        try:
            with self.assertRaises(SystemExit):
                agent.run(self.cfg)
        finally:
            restore()
        self.assertTrue(self.events("decided"), "the commit record must be written before the crash")
        self.assertFalse(self.events("action"), "no action may be recorded when the ledger write never happened")

        agent.run(self.cfg)                                   # start again
        txn, item_id = self.decided_txn_for_flagged()
        self.assertEqual(len(self.rows(txn)), 1)
        self.assertEqual(len([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id]), 1)
        self.assertEqual(len(self.events("action", txn)), 1)
        self.assertTrue(self.chain_ok())

    def test_crash_after_the_ledger_row_before_the_approval(self):
        restore = self.crash_on(approvals.Approvals, "request")
        try:
            with self.assertRaises(SystemExit):
                agent.run(self.cfg)
        finally:
            restore()
        txn, item_id = self.decided_txn_for_flagged()
        self.assertEqual(len(self.rows(txn)), 1, "the ledger row landed before the crash")
        self.assertEqual([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id], [],
                         "the approval did not land before the crash")

        agent.run(self.cfg)
        self.assertEqual(len(self.rows(txn)), 1, "the recovery must not write the row twice")
        self.assertEqual(len([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id]), 1,
                         "the recovery must queue the item the crash dropped")
        self.assertEqual(len(self.events("action", txn)), 1)
        self.assertTrue(self.chain_ok())

    def test_crash_after_the_approval_before_the_action_record(self):
        # crash on the closing record of the held document only (01 is filed normally first)
        restore = self.crash_on(audit.AuditLog, "log",
                                when=lambda *a, **k: "action" in a[1:] and str(k.get("txn", "")).endswith("02-changed.txt"))
        try:
            with self.assertRaises(SystemExit):
                agent.run(self.cfg)
        finally:
            restore()
        txn, item_id = self.decided_txn_for_flagged()
        self.assertEqual(len(self.rows(txn)), 1)
        self.assertEqual(len([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id]), 1)
        self.assertFalse(self.events("action", txn), "the held document must have no closing record yet")

        agent.run(self.cfg)
        self.assertEqual(len(self.rows(txn)), 1)
        self.assertEqual(len(self.events("action", txn)), 1)
        self.assertEqual(len([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id]), 1)
        self.assertTrue(self.chain_ok())

    def test_crash_after_everything_before_the_message_is_marked_seen(self):
        restore = self.crash_on(ledger.Ledger, "mark_seen")
        try:
            with self.assertRaises(SystemExit):
                agent.run(self.cfg)
        finally:
            restore()
        first = self.events("action")
        self.assertTrue(first)

        agent.run(self.cfg)                                   # the same documents are read again
        for e in first:
            txn = e["data"]["txn"]
            self.assertEqual(len(self.rows(txn)), 1, f"{txn} was counted twice after a restart")
            self.assertEqual(len(self.events("action", txn)), 1, f"{txn} recorded its action twice")
        self.assertTrue(self.events("duplicate_skipped"), "a restart must skip work it already recorded")
        self.assertTrue(self.chain_ok())


class TestHumanDecisionsSurviveACrash(Base):
    def test_an_answer_is_applied_even_if_the_archive_step_is_lost(self):
        agent.run(self.cfg)
        _txn, item_id = self.decided_txn_for_flagged()
        appr = approvals.Approvals("traces/latest")
        appr.decide(item_id, "approve", "checked with the vendor")

        restore = self.crash_on(approvals.Approvals, "archive")
        try:
            with self.assertRaises(SystemExit):
                agent.run(self.cfg)
        finally:
            restore()

        agent.run(self.cfg)                                   # the decided file is still there, so the answer is applied
        db = sqlite3.connect("ledger/doubtpilot.db")
        try:
            status = db.execute("SELECT status FROM docs WHERE ref=?", ("A-2",)).fetchall()
        finally:
            db.close()
        self.assertEqual(status, [("approved",)])
        self.assertEqual([e for e in self.events("human_decision") if e["data"]["id"] == item_id].__len__(), 1,
                         "the decision must be recorded once, not once per restart")
        self.assertEqual([p for p in approvals.Approvals("traces/latest").pending() if p["id"] == item_id], [])
        self.assertTrue(self.chain_ok())


if __name__ == "__main__":
    unittest.main()
