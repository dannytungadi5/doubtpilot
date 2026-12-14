"""Repository hygiene and run-folder safety.

Two things this file protects:

* No audit signing key is ever tracked in the repository, and the gitignore rule that keeps it out still works.
* A run-time key is generated per run folder, is never printed, and can be supplied from the environment instead.
* The unattended demo cannot delete or overwrite records that belong to the directory it was started from.
"""
import io, os, stat, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from doubtpilot import audit, demo  # noqa: E402


def git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


class TestNoCommittedKeys(unittest.TestCase):
    def test_no_signing_key_is_tracked(self):
        tracked = git("ls-files")
        if tracked is None:
            self.skipTest("git is not available here")
        offenders = [f for f in tracked.splitlines() if f.endswith(".key") or f.endswith(".jsonl.key")]
        self.assertEqual(offenders, [], "a signing key is tracked in the repository")

    def test_gitignore_still_ignores_run_keys(self):
        if git("rev-parse", "--git-dir") is None:
            self.skipTest("not a git checkout")
        for path in ("traces/latest/audit.jsonl.key", "traces/sample/audit.jsonl.key"):
            ignored = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
            self.assertEqual(ignored.returncode, 0, f"{path} is not covered by .gitignore")

    def test_sample_run_ships_no_key(self):
        self.assertTrue((ROOT / "traces/sample/audit.jsonl").exists(), "the sample run should still be committed")
        self.assertFalse((ROOT / "traces/sample/audit.jsonl.key").exists(), "the sample run must not ship its signing key")


class TestRuntimeKey(unittest.TestCase):
    def test_each_run_folder_gets_its_own_key_and_mode_0600(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            la, lb = audit.AuditLog(os.path.join(a, "audit.jsonl")), audit.AuditLog(os.path.join(b, "audit.jsonl"))
            ka, kb = Path(a, "audit.jsonl.key"), Path(b, "audit.jsonl.key")
            self.assertTrue(ka.exists() and kb.exists())
            self.assertEqual(stat.S_IMODE(ka.stat().st_mode), 0o600)
            self.assertEqual(len(ka.read_text().strip()), 64)
            self.assertNotEqual(ka.read_text(), kb.read_text(), "two run folders must not share a signing key")
            self.assertNotEqual(la.key, lb.key)

    def test_loose_permissions_are_tightened(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            audit.AuditLog(path).log("run_start")
            key = Path(path + ".key")
            os.chmod(key, 0o644)
            audit.AuditLog(path)
            self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)

    def test_key_from_environment_writes_no_key_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            os.environ[audit.KEY_ENV] = "ab" * 32
            try:
                log = audit.AuditLog(path)
                log.log("run_start", source="env")
                self.assertFalse(Path(path + ".key").exists(), "no key file may be written when the key comes from the environment")
                self.assertTrue(audit.AuditLog(path, create_key=False).verify())
                self.assertFalse(audit.AuditLog(path, create_key=False, key=b"cd" * 32).verify(),
                                 "a different key must not verify the chain")
            finally:
                del os.environ[audit.KEY_ENV]

    def test_missing_key_is_reported_not_invented(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            audit.AuditLog(path).log("run_start")
            Path(path + ".key").unlink()
            with self.assertRaises(audit.MissingKey):
                audit.AuditLog(path, create_key=False)
            self.assertFalse(Path(path + ".key").exists(), "verifying must not create a key")

    def test_chain_verifies_and_detects_edits(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            log = audit.AuditLog(path)
            for i in range(3):
                log.log("action", message=f"m{i}")
            self.assertTrue(audit.AuditLog(path, create_key=False).verify())
            lines = Path(path).read_text().splitlines()
            lines[1] = lines[1].replace('"m1"', '"m2"')
            Path(path).write_text("\n".join(lines) + "\n")
            self.assertFalse(audit.AuditLog(path, create_key=False).verify())


class TestDemoIsolation(unittest.TestCase):
    def test_demo_does_not_touch_the_callers_records(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "traces/latest").mkdir(parents=True)
            (root / "ledger").mkdir()
            (root / "demo_inbox").mkdir()
            records = {
                "traces/latest/audit.jsonl": '{"event":"run_start","caller":true}\n',
                "traces/latest/digest.md": "my own digest\n",
                "ledger/doubtpilot.db": "my own ledger",
                "demo_inbox/mine.eml": "Subject: my own document\n",
            }
            for rel, body in records.items():
                (root / rel).write_text(body)
            before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
            cwd = os.getcwd()
            os.chdir(root)
            try:
                with redirect_stdout(io.StringIO()):
                    demo.main(pause=0.2)
            finally:
                os.chdir(cwd)
            for rel, body in records.items():
                self.assertTrue((root / rel).exists(), f"{rel} was deleted by the demo")
                self.assertEqual((root / rel).read_text(), body, f"{rel} was overwritten by the demo")
            self.assertEqual(before, sorted(str(p.relative_to(root)) for p in root.rglob("*")),
                             "the demo left files behind in the caller's directory")
            self.assertEqual(len(list(Path(tempfile.gettempdir()).glob("doubtpilot-demo-*"))), 0,
                             "the demo did not clean up its own temporary folder")


if __name__ == "__main__":
    unittest.main()
