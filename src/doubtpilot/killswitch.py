"""One action stops everything: a STOP file in the run dir, or SIGTERM."""
import signal
from pathlib import Path

_sigterm = False

def _handle_sigterm(signum, frame):
    global _sigterm
    _sigterm = True

signal.signal(signal.SIGTERM, _handle_sigterm)

class Stopped(Exception):
    """Raised the moment the kill switch fires; pending work is cancelled."""

def check(run_dir) -> None:
    if _sigterm:
        raise Stopped("SIGTERM received")
    if Path(run_dir, "STOP").exists():
        raise Stopped("STOP file found")
