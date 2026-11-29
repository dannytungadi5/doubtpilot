"""Self-recovery: retries with backoff, quarantine, heartbeat, and fault injection for the demo and tests."""
import json, os, time
from pathlib import Path
from .budget import BudgetExceeded
from .killswitch import Stopped

def with_retries(fn, retries, backoff, on_retry=None):
    """Call fn(attempt). Kill switch and budget stops pass straight through; other errors are retried."""
    attempt = 0
    while True:
        try:
            return fn(attempt)
        except (Stopped, BudgetExceeded):
            raise
        except Exception as e:  # noqa: BLE001 - the whole point is to survive any detector bug
            if attempt >= retries:
                raise
            if on_retry:
                on_retry(attempt + 1, e)
            time.sleep(backoff * (2 ** attempt))
            attempt += 1

class Heartbeat:
    def __init__(self, run_dir):
        self.path = Path(run_dir) / "heartbeat.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def beat(self, state="RUNNING", **extra):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ts": time.time(), "pid": os.getpid(), "state": state, **extra}))
        tmp.replace(self.path)

    @staticmethod
    def read(run_dir):
        try:
            return json.loads((Path(run_dir) / "heartbeat.json").read_text())
        except (OSError, ValueError):
            return None

def health(run_dir, max_age=30.0):
    """Returns (ok, text). A finished, stopped or paused agent is healthy; a silent running one is not."""
    hb = Heartbeat.read(run_dir)
    if hb is None:
        return False, "no heartbeat yet"
    age = time.time() - hb["ts"]
    if hb["state"] != "RUNNING":
        return True, f"{hb['state']} ({age:.0f}s ago)"
    if age > max_age:
        return False, f"STALE: last heartbeat {age:.0f}s ago while RUNNING"
    return True, f"RUNNING (heartbeat {age:.1f}s ago)"

class Faults:
    """FAULT_INJECT='msgid:transient,msgid2:permanent,msgid3:crash'.
    transient: fails on the first attempt only (retry fixes it). permanent: always fails (quarantine).
    crash: kills the process once (the supervisor restarts it)."""
    def __init__(self, spec, run_dir):
        self.rules = {}
        for part in (spec or "").split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                self.rules[k.strip()] = v.strip()
        self.run_dir = Path(run_dir)

    def hit(self, msg_id, attempt):
        kind = self.rules.get(msg_id)
        if kind == "transient" and attempt == 0:
            raise RuntimeError("injected transient fault")
        if kind == "permanent":
            raise RuntimeError("injected permanent fault")
        if kind == "crash":
            marker = self.run_dir / f".crashed-{msg_id}"
            if not marker.exists():
                marker.write_text("x")
                os._exit(13)
