"""The end-to-end story (utility bill + card payments + fake follow-up) and the benchmark regression floor."""
import io, contextlib, json, os, shutil, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src")); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "benchmark"))
from doubtpilot import agent, digest
from doubtpilot.config import Config
import demo_story

class TestStory(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd(); self.d = tempfile.mkdtemp(); os.chdir(self.d); os.makedirs("inbox")
        for f, s, sub, b in demo_story.DAY:
            open(f"inbox/{f}", "w").write(f"From: {s}\nSubject: {sub}\nContent-Type: text/plain\n\n{b}\n")
    def tearDown(self):
        os.chdir(self.old); shutil.rmtree(self.d, ignore_errors=True)

    def test_story(self):
        c = Config(); c.mock_maildir = "inbox"; c.max_retries = 0
        agent.run(c)
        ev = [json.loads(l) for l in open("traces/latest/audit.jsonl")]
        act = {e["data"]["message"]: e["data"]["action"] for e in ev if e["event"] == "action"}
        self.assertEqual(act["02-this-month"], "file")
        self.assertEqual(act["03-card-pays"], "record")
        self.assertEqual(act["04-card-again"], "flag")          # same charge twice the same day
        self.assertEqual(act["05-fake-followup"], "flag")       # "bank details have changed"
        self.assertEqual(len([e for e in ev if e["event"] == "reconciled"]), 1)
        self.assertEqual(len([e for e in ev if e["event"] == "double_payment"]), 1)
        text = open("traces/latest/digest.md").read()
        self.assertIn("Reconciliation", text); self.assertIn("paid twice", text)

    def test_reconciliation_is_not_repeated_on_the_next_pass(self):
        c = Config(); c.mock_maildir = "inbox"; c.max_retries = 0
        agent.run(c); agent.run(c)
        n = sum(1 for l in open("traces/latest/audit.jsonl") if '"reconciled"' in l)
        self.assertEqual(n, 1)

class TestBenchmarkFloor(unittest.TestCase):
    """Regression floor: v1 and v2 never get worse; v3 and v4 are tuned after their first locked run (see results files)."""
    def run_bench(self, name):
        mod = __import__(name)
        with contextlib.redirect_stdout(io.StringIO()):
            _, misses = mod.main()
        return {m.split(":")[0] for m in misses}
    def test_v1(self):
        self.assertEqual(self.run_bench("heldout"), {"a05", "c06"})
    def test_v2_tuned_set(self):
        self.assertEqual(self.run_bench("heldout2"), set())
    def test_v3_now_tuned(self):
        # v3 was locked at 29/34 (results_v3.md). After the fixes it is a tuned set like v2: a regression floor only.
        self.assertEqual(self.run_bench("heldout3"), set())
    def test_v5_messy_documents_after_fixes(self):
        # round 1 (results_v5_round1.md): 16/25 with doubt, 13/25 without. s04 stays a "miss" by the old label only:
        # the amount is now read correctly (111), so filing it is arguably right.
        self.assertEqual(self.run_bench("heldout5"), {"s04"})
    def test_v4_fixed_after_first_run(self):
        # v4 round 1 (before any fix) was 14/26: results_v4_round1.md. Round 2 is after the fixes.
        self.assertEqual(self.run_bench("heldout4"), set())

if __name__ == "__main__":
    unittest.main()
