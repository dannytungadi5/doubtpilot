"""The kill switch has to reach inside work that blocks.

The old behaviour: the switch was only checked at loop boundaries, so a model request or one IMAP round trip held the
run open until the socket answered (20 s, or much longer against a server that never answers). These tests use a slow
HTTP endpoint and a stalling IMAP server and assert the run stops in well under a second after STOP appears.
"""
import json, os, shutil, socketserver, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

from doubtpilot import killswitch  # noqa: E402
from doubtpilot.config import Config  # noqa: E402
from doubtpilot.imap_source import read_imap  # noqa: E402
from doubtpilot.llm_http import HTTPProvider  # noqa: E402
from fake_imap import serve, eml  # noqa: E402

ABORT_BUDGET = 2.0     # seconds from STOP to Stopped; the socket timeouts are 20 s


def stop_soon(run_dir, delay=0.25):
    """Create the STOP file the way an operator would, from another thread."""
    def fire():
        time.sleep(delay)
        os.makedirs(run_dir, exist_ok=True)
        open(os.path.join(run_dir, "STOP"), "w").close()
    t = threading.Thread(target=fire, daemon=True)
    t.start()
    return t


class SlowLLM(BaseHTTPRequestHandler):
    delay = 10.0
    def do_POST(self):
        time.sleep(self.delay)
        body = b'{"choices":[{"message":{"content":"{}"}}],"usage":{}}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass


class FastLLM(BaseHTTPRequestHandler):
    def do_POST(self):
        body = b'{"choices":[{"message":{"content":"{\\"ok\\": true}"}}],"usage":{}}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass


class TestStopDuringAModelRequest(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), SlowLLM)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        self.srv.shutdown()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_stop_abandons_a_request_in_flight(self):
        prov = HTTPProvider(self.url, "test-key", "test-model", timeout=20.0)
        cancel = killswitch.Cancel(self.dir)
        stop_soon(self.dir)
        t0 = time.time()
        with self.assertRaises(killswitch.Stopped):
            prov.complete("extract", "prompt", cancel=cancel)
        self.assertLess(time.time() - t0, ABORT_BUDGET, "the request was not abandoned when STOP appeared")

    def test_deadline_bounds_a_request(self):
        prov = HTTPProvider(self.url, "test-key", "test-model", timeout=20.0)
        cancel = killswitch.Cancel(self.dir, deadline=time.monotonic() + 0.3)
        t0 = time.time()
        with self.assertRaises(killswitch.Stopped):
            prov.complete("extract", "prompt", cancel=cancel)
        self.assertLess(time.time() - t0, ABORT_BUDGET)

    def test_without_a_token_the_provider_still_works_as_before(self):
        """A fast endpoint, no token: the normal path is unchanged."""
        fast = ThreadingHTTPServer(("127.0.0.1", 0), FastLLM)
        fast.daemon_threads = True
        threading.Thread(target=fast.serve_forever, daemon=True).start()
        try:
            prov = HTTPProvider(f"http://127.0.0.1:{fast.server_address[1]}/v1", "k", "m", timeout=20.0)
            text, cost = prov.complete("extract", "prompt")
            self.assertEqual((text, cost), ('{"ok": true}', 0.0))
        finally:
            fast.shutdown()
            fast.server_close()


class TestStopDuringAnImapRoundTrip(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.srv = serve([eml("Invoice AF-1", "Invoice number: AF-1")], password="pw",
                         stall_on="UID FETCH", stall_seconds=30)
        self.cfg = Config()
        self.cfg.imap_host, self.cfg.imap_port = "127.0.0.1", self.srv.server_address[1]
        self.cfg.imap_ssl, self.cfg.imap_user, self.cfg.imap_password = False, "demo", "pw"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_stop_abandons_a_fetch_that_never_answers(self):
        cancel = killswitch.Cancel(self.dir)
        threading.Thread(target=self._stop_when_fetching, args=(cancel,), daemon=True).start()
        t0 = time.time()
        with self.assertRaises(killswitch.Stopped):
            read_imap(self.cfg, cancel=cancel)
        self.assertLess(time.time() - t0, ABORT_BUDGET)
        self.assertTrue(any(c.startswith("UID FETCH") for c in self.srv.seen))

    def _stop_when_fetching(self, cancel):
        for _ in range(200):
            if any(c.startswith("UID FETCH") for c in self.srv.seen):
                break
            time.sleep(0.02)
        open(os.path.join(self.dir, "STOP"), "w").close()


class TestStopInsideTheRealRun(unittest.TestCase):
    """End to end: `run --imap` against a server that never answers FETCH, STOP written mid-call."""

    def test_the_run_exits_promptly_and_records_the_abort(self):
        work = tempfile.mkdtemp()
        srv = serve([eml("Invoice AF-2", "Invoice number: AF-2")], password="pw",
                    stall_on="UID FETCH", stall_seconds=30)
        try:
            env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), IMAP_HOST="127.0.0.1",
                       IMAP_PORT=str(srv.server_address[1]), IMAP_SSL="false", IMAP_USER="demo",
                       IMAP_PASSWORD="pw", POLL_INTERVAL="1")
            p = subprocess.Popen([sys.executable, "-m", "doubtpilot", "run", "--imap", "--loop"], cwd=work,
                                 env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            run_dir = os.path.join(work, "traces/latest")
            for _ in range(300):
                if any(c.startswith("UID FETCH") for c in srv.seen):
                    break
                time.sleep(0.02)
            else:
                p.kill()
                self.fail("the agent never reached the FETCH that should block")
            t0 = time.time()
            os.makedirs(run_dir, exist_ok=True)
            open(os.path.join(run_dir, "STOP"), "w").close()
            p.wait(timeout=15)
            self.assertLess(time.time() - t0, ABORT_BUDGET + 2.0, "the run kept waiting on the socket after STOP")
            events = [json.loads(l)["event"] for l in open(os.path.join(run_dir, "audit.jsonl"))]
            self.assertIn("run_aborted", events)
        finally:
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
