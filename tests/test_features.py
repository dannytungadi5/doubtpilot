"""Approval queue, self-recovery, budget guard, digest and input adapters."""
import json, os, subprocess, sys, tempfile, time, unittest
from contextlib import contextmanager
SRC = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, SRC)
from doubtpilot import agent, audit, digest, recovery, sources
from doubtpilot.approvals import Approvals
from doubtpilot.budget import Budget, BudgetExceeded
from doubtpilot.config import Config
from doubtpilot.ledger import Ledger
from doubtpilot.seed import seed

RUN = "traces/latest"

def wr(path, data):
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)

def rd(path):
    with open(path) as f:
        return f.read()

def lines(path):
    return rd(path).splitlines()

@contextmanager
def workdir():
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        try:
            yield d
        finally:
            os.chdir(old)

def cfg(**kw):
    c = Config(); c.mock_maildir = "inbox"; c.retry_backoff = 0.01
    for k, v in kw.items(): setattr(c, k, v)
    return c

def events(name=None):
    ev = [json.loads(l) for l in lines(f"{RUN}/audit.jsonl")]
    return [e for e in ev if name is None or e["event"] == name]

def statuses():
    return dict(Ledger().db.execute("SELECT ref, status FROM docs").fetchall())

class TestApprovals(unittest.TestCase):
    def test_flagged_items_wait_and_decisions_are_applied_and_audited(self):
        with workdir():
            seed("inbox")
            agent.run(cfg())
            pend = Approvals(RUN).pending()
            self.assertEqual(len(pend), 11)
            self.assertTrue(all(p["reason"] for p in pend))
            a, b = pend[0], pend[1]
            appr = Approvals(RUN)
            appr.decide(a["id"], "approve", "checked with the vendor")
            appr.decide(b["id"], "reject")
            agent.run(cfg())
            st = statuses()
            self.assertEqual(st[a["ref"]], "approved")
            self.assertEqual(st[b["ref"]], "rejected")
            self.assertEqual(len(Approvals(RUN).pending()), 9)
            self.assertEqual([e["data"]["verdict"] for e in events("human_decision")], ["approve", "reject"])
            self.assertTrue(audit.AuditLog(f"{RUN}/audit.jsonl").verify())

    def test_silence_is_a_no(self):
        with workdir():
            seed("inbox")
            agent.run(cfg())
            agent.run(cfg(approval_timeout=0))
            self.assertEqual(Approvals(RUN).pending(), [])
            self.assertEqual(len(events("approval_timeout")), 11)
            self.assertEqual(sum(1 for s in statuses().values() if s == "rejected"), 11)

    def test_unknown_id_and_bad_verdict(self):
        with workdir():
            appr = Approvals(RUN)
            with self.assertRaises(KeyError): appr.decide("nope", "approve")
            appr.request("x", "invoice", "r", "why", "sum")
            with self.assertRaises(ValueError): appr.decide("x", "maybe")

class TestRecovery(unittest.TestCase):
    def test_with_retries(self):
        calls = []
        def flaky(n):
            calls.append(n)
            if n < 2: raise ValueError("boom")
            return "ok"
        self.assertEqual(recovery.with_retries(flaky, 3, 0), "ok")
        self.assertEqual(calls, [0, 1, 2])
        with self.assertRaises(ValueError): recovery.with_retries(lambda n: 1 / 0 if False else (_ for _ in ()).throw(ValueError()), 1, 0)

    def test_transient_fault_is_retried_and_result_is_unchanged(self):
        with workdir():
            seed("inbox")
            r = agent.run(cfg(fault_inject="03-internet:transient"))
            self.assertNotIn("quarantine", r)
            self.assertEqual(len(events("retry")), 1)
            self.assertEqual(statuses()["NS-2210"], "filed")

    def test_permanent_fault_is_quarantined_and_the_rest_continue(self):
        with workdir():
            seed("inbox")
            r = agent.run(cfg(fault_inject="03-internet:permanent"))
            self.assertEqual(r["quarantine"], 1)
            self.assertEqual(statuses()["error:03-internet"], "quarantined")
            self.assertIn("filed", statuses().values())
            self.assertTrue(os.path.exists(f"{RUN}/cards/03-internet.md"))
            self.assertEqual(len(events("quarantined")), 1)
            agent.run(cfg(fault_inject="03-internet:permanent"))
            self.assertEqual(len(events("quarantined")), 1, "quarantined message was retried on the next run")

    def test_heartbeat_and_health(self):
        with workdir():
            ok, _ = recovery.health(RUN)
            self.assertFalse(ok)
            seed("inbox"); agent.run(cfg())
            ok, text = recovery.health(RUN)
            self.assertTrue(ok); self.assertIn("DONE", text)
            recovery.Heartbeat(RUN).beat("RUNNING")
            self.assertTrue(recovery.health(RUN)[0])
            self.assertFalse(recovery.health(RUN, max_age=-1)[0])

    def test_supervisor_restarts_a_crashed_agent_and_nothing_runs_twice(self):
        with tempfile.TemporaryDirectory() as d:
            seed(os.path.join(d, "inbox"))
            env = dict(os.environ, PYTHONPATH=SRC, POLL_INTERVAL="1", FAULT_INJECT="10-card-ok:crash")
            p = subprocess.Popen([sys.executable, "-m", "doubtpilot", "run", "--mock", "--loop", "--supervise",
                                  "--inbox", "inbox"], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            log = os.path.join(d, RUN, "audit.jsonl")
            deadline = time.time() + 40
            while time.time() < deadline:
                done = [json.loads(l) for l in lines(log)] if os.path.exists(log) else []
                if sum(1 for e in done if e["event"] == "action") >= 18:
                    break
                time.sleep(0.5)
            wr(os.path.join(d, RUN, "STOP"), "x")
            self.assertEqual(p.wait(timeout=20), 0)
            sup = [json.loads(l)["event"] for l in lines(os.path.join(d, RUN, "supervisor.jsonl"))]
            self.assertIn("agent_died", sup)
            self.assertGreaterEqual(sup.count("agent_started"), 2)
            acts = [json.loads(l)["data"]["message"] for l in lines(log) if json.loads(l)["event"] == "action"]
            self.assertEqual(len(acts), 18)
            self.assertEqual(len(acts), len(set(acts)))
            self.assertTrue(audit.AuditLog(log).verify())

class TestBudget(unittest.TestCase):
    def test_caps(self):
        b = Budget(max_messages=2, max_errors=2, max_cost=0.5)
        b.before_message(); b.message_done(); b.before_message(); b.message_done()
        with self.assertRaises(BudgetExceeded): b.before_message()
        b.error()
        with self.assertRaises(BudgetExceeded): b.error()
        with self.assertRaises(BudgetExceeded): b.charge(0.6)

    def test_message_cap_pauses_cleanly_and_next_run_finishes(self):
        with workdir():
            seed("inbox")
            r = agent.run(cfg(max_messages=5))
            self.assertTrue(r["paused"]); self.assertIn("message cap", r["reason"])
            self.assertEqual(len(events("action")), 5)
            self.assertEqual(len(events("budget_pause")), 1)
            self.assertEqual(recovery.Heartbeat.read(RUN)["state"], "PAUSED (budget)")
            r2 = agent.run(cfg())
            self.assertNotIn("paused", r2)
            acts = [e["data"]["message"] for e in events("action")]
            self.assertEqual(len(acts), 18); self.assertEqual(len(acts), len(set(acts)))

    def test_error_circuit_breaker(self):
        with workdir():
            seed("inbox")
            r = agent.run(cfg(fault_inject="01-powerbill:permanent,02-powerbill-prev:permanent,03-internet:permanent", max_errors=2))
            self.assertTrue(r["paused"]); self.assertIn("circuit breaker", r["reason"])
            self.assertEqual(len(events("quarantined")), 2)
            self.assertLess(len(events("action")), 18)

class TestDigest(unittest.TestCase):
    def test_digest_sections(self):
        with workdir():
            seed("inbox")
            agent.run(cfg(fault_inject="03-internet:permanent"))
            text = rd(f"{RUN}/digest.md")
            for s in ("## Needs you (11)", "## Handled automatically", "## Held or rejected, and why",
                      "## Reliability", "QUARANTINED 03-internet", "## Budget this run", "python3 -m doubtpilot approve"):
                self.assertIn(s, text)

class TestCLI(unittest.TestCase):
    def test_cli_flow(self):
        with workdir() as d:
            seed("inbox")
            env = dict(os.environ, PYTHONPATH=SRC, MOCK_MAILDIR="inbox")
            def cli(*a):
                return subprocess.run([sys.executable, "-m", "doubtpilot", *a], env=env, capture_output=True, text=True)
            self.assertEqual(cli("health").returncode, 1)
            self.assertEqual(cli("run", "--mock").returncode, 0)
            self.assertEqual(cli("health").returncode, 0)
            self.assertIn("11 waiting", cli("approvals").stdout)
            self.assertEqual(cli("approve", "12-card-micro", "--note", "ok").returncode, 0)
            self.assertEqual(cli("approve", "no-such-item").returncode, 1)
            cli("run", "--mock")
            self.assertIn("10 waiting", cli("approvals").stdout)
            out = cli("digest").stdout
            self.assertIn("12-card-micro: approve (human)", out)
            self.assertEqual(cli("replay").returncode, 0)

class TestAdapters(unittest.TestCase):
    def test_csv_bank_export(self):
        with workdir():
            os.mkdir("in")
            wr("in/bank.csv", 
                "Date,Description,Amount,Card,Type\n2026-11-20,Corner Cafe,-12.50,4421,debit\n"
                "2026-11-21,Salary,2500.00,4421,credit\n2026-11-22,Zx Verify Ltd,-1.00,4421,debit\n"
                "2026-11-23,,,4421,debit\n")
            msgs = sources.read_dir("in")
            self.assertEqual([m.id for m in msgs], ["bank.csv#1", "bank.csv#3", "bank.csv#4"])
            self.assertIn("charged USD 12.50 at Corner Cafe on 2026-11-20", msgs[0].body)
            r = agent.run(cfg(mock_maildir="in"))
            st = statuses()
            self.assertEqual(r.get("record", 0) + r.get("file", 0) + r.get("accept", 0), 1)
            self.assertEqual(r["flag"], 2)
            self.assertTrue(any(k.startswith("unparsed:") for k in st))

    def test_text_html_eml_and_unreadable(self):
        with workdir():
            os.mkdir("in")
            wr("in/inv.txt", "From: billing@shop.example\nSubject: Invoice A-1\n\nInvoice number: A-1\nAmount due: USD 20.00\nDue date: 2026-12-30\n")
            wr("in/inv.html", "<html><body><p>Invoice number: H-9</p><p>Amount due: USD 33.00</p><p>Due date: 2026-12-31</p><script>x()</script></body></html>")
            wr("in/blob.txt", b"\xff\xfe\x00garbage")
            wr("in/notes.docx", "ignored")
            wr("in/.hidden.txt", "ignored")
            msgs = {m.id: m for m in sources.read_dir("in")}
            self.assertEqual(set(msgs), {"inv.txt", "inv.html", "blob.txt"})
            self.assertEqual(msgs["inv.txt"].sender, "billing@shop.example")
            self.assertIn("x()", msgs["inv.html"].body)   # script text is kept on purpose so the scanner can read hidden instructions
            r = agent.run(cfg(mock_maildir="in"))
            self.assertEqual(r.get("file", 0), 2)
            self.assertEqual(r["flag"], 1)

    def test_half_written_files_wait(self):
        with workdir():
            os.mkdir("in")
            wr("in/new.txt", "x")
            self.assertEqual(sources.read_dir("in", settle=60), [])
            self.assertEqual(len(sources.read_dir("in", settle=0)), 1)

if __name__ == "__main__":
    unittest.main()
