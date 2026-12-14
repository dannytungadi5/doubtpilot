"""One action stops everything: a STOP file in the run dir, or SIGTERM.

`Cancel` is the token that carries the switch into work that would otherwise block: a model request over HTTPS or one
IMAP round trip. Those calls run in a worker thread that the loop watches, so the moment the switch fires the call is
abandoned and nothing it returns is ever used. A deadline works the same way, which is what stops one slow server from
holding the run open."""
import signal, threading, time
from pathlib import Path

_sigterm = False

def _handle_sigterm(signum, frame):
    global _sigterm
    _sigterm = True

signal.signal(signal.SIGTERM, _handle_sigterm)

POLL = 0.05

class Stopped(Exception):
    """Raised the moment the kill switch fires; pending work is cancelled."""

def check(run_dir) -> None:
    if _sigterm:
        raise Stopped("SIGTERM received")
    if run_dir is not None and Path(run_dir, "STOP").exists():
        raise Stopped("STOP file found")

class Cancel:
    """The kill switch as a token, for calls that block: `call()` abandons them, `remaining()` bounds their timeout."""

    def __init__(self, run_dir=None, deadline=None):
        self.run_dir = Path(run_dir) if run_dir is not None else None
        self.deadline = deadline          # time.monotonic() value, or None

    def reason(self):
        if _sigterm:
            return "SIGTERM received"
        if self.run_dir is not None and (self.run_dir / "STOP").exists():
            return "STOP file found"
        if self.deadline is not None and time.monotonic() >= self.deadline:
            return "deadline reached"
        return None

    def triggered(self) -> bool:
        return self.reason() is not None

    def check(self) -> None:
        reason = self.reason()
        if reason:
            raise Stopped(reason)

    def remaining(self, cap: float) -> float:
        """The timeout to use for the next call: the configured cap, or less if the deadline is closer."""
        if self.deadline is None:
            return cap
        return max(POLL, min(cap, self.deadline - time.monotonic()))

    def call(self, fn, poll: float = POLL):
        """Run one blocking call and watch it. When the switch fires the call is abandoned and `Stopped` is raised, so
        the agent stops now instead of after the request finishes; the abandoned thread's result is never used."""
        box = {}
        def run():
            try:
                box["value"] = fn()
            except BaseException as e:  # noqa: BLE001 - handed back to the waiting thread unchanged
                box["error"] = e
        t = threading.Thread(target=run, daemon=True, name="doubtpilot-call")
        t.start()
        while t.is_alive():
            self.check()
            t.join(poll)
        self.check()          # a call that failed because the deadline cut it short is a stop, not a provider error
        if "error" in box:
            raise box["error"]
        return box.get("value")
