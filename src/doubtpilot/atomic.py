"""Atomic file writes. A reader never sees a half-written file and a crash never leaves a torn record behind.

Every record the agent writes for a human (approval items, evidence cards, the digest, the heartbeat) goes through
here: write a temporary file in the same directory, flush and fsync it, then `os.replace` it over the real name. The
rename is atomic on POSIX, so the file is either the old one or the complete new one."""
import os, tempfile
from pathlib import Path

def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            Path(tmp).unlink()          # only ever the temporary file this call just created
        except OSError:
            pass
        raise
