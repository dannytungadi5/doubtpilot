"""Append-only, tamper-evident audit log. Every decision, one JSON line.

Each line carries the previous line's hash, and the hash is a keyed HMAC-SHA256, so a line cannot be edited, and a
forged line cannot be appended, by someone who has the log but not the key. A small head file (`<log>.head`) records how
many lines there should be and the last hash, so deleting the last lines is caught too.

Where the key comes from: it is generated at run time with `os.urandom` the first time a run directory is used, written
to `<log>.key` with mode 0600 inside that run folder, and never committed to the repository (the run folder is
gitignored and `tests/test_repo_hygiene.py` fails if a key file is ever tracked again). To keep the key out of the run
folder entirely, set `DOUBTPILOT_AUDIT_KEY` to a 64-character hex string (from a secret manager or an environment
variable); the log then signs and verifies with that key and writes no key file.

Honest limit: by default the key sits next to the log, so this is tamper-evident against edits of the log file, not
against someone who can also read the key. To close that gap, keep the key outside the run folder (`DOUBTPILOT_AUDIT_KEY`)
and copy the head hash (shown by `replay` and in the digest) somewhere the agent cannot write."""
import hashlib, hmac, json, os, stat, time
from pathlib import Path

KEY_ENV = "DOUBTPILOT_AUDIT_KEY"
MIN_KEY_BYTES = 16


class MissingKey(Exception):
    """The log cannot be verified because its signing key is not here and was never committed."""


def key_from_env():
    """The key from `DOUBTPILOT_AUDIT_KEY`, or None. Never logged, never written to disk."""
    raw = os.environ.get(KEY_ENV, "").strip()
    if not raw:
        return None
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        raise ValueError(f"{KEY_ENV} must be hex characters") from None
    if len(key) < MIN_KEY_BYTES:
        raise ValueError(f"{KEY_ENV} must be at least {MIN_KEY_BYTES} bytes (32 hex characters)")
    return key


def read_entries(path):
    """Every entry in a log, oldest first. A line that cannot be parsed is skipped, not guessed at."""
    out = []
    p = Path(path)
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out

class AuditLog:
    def __init__(self, path, create_key=True, key=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path = Path(str(self.path) + ".key")
        self.head_path = Path(str(self.path) + ".head")
        if key is not None:
            self.key = key                     # supplied by a caller (replay --key-file, tests)
        elif key_from_env() is not None:
            self.key = key_from_env()          # supplied by the environment; no key file is written
        elif self.key_path.exists():
            self._tighten(self.key_path)
            self.key = bytes.fromhex(self.key_path.read_text().strip())
        elif create_key:
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(os.urandom(32).hex())
            self.key = bytes.fromhex(self.key_path.read_text().strip())
        else:
            raise MissingKey(f"no signing key for {self.path}: it is generated at run time and never committed")
        self.prev = "GENESIS"
        self.count = 0
        if self.path.exists():
            lines = self.path.read_text().strip().splitlines()
            if lines:
                self.prev = json.loads(lines[-1])["hash"]
                self.count = len(lines)

    @staticmethod
    def _tighten(path):
        """A key file left readable by other users is a leak; fix the mode instead of failing the run."""
        try:
            if stat.S_IMODE(path.stat().st_mode) & 0o077:
                os.chmod(path, 0o600)
        except OSError:
            pass

    def _mac(self, payload: str) -> str:
        return hmac.new(self.key, payload.encode(), hashlib.sha256).hexdigest()

    def _entry_hash(self, entry: dict) -> str:
        return self._mac(json.dumps(entry, sort_keys=True))

    def _write_head(self):
        head = {"count": self.count, "hash": self.prev, "mac": self._mac(f"head:{self.count}:{self.prev}")}
        tmp = Path(str(self.head_path) + ".tmp")
        tmp.write_text(json.dumps(head))
        os.replace(tmp, self.head_path)

    def log(self, event: str, **data) -> dict:
        entry = {"ts": round(time.time(), 3), "event": event, "data": data, "prev": self.prev}
        entry["hash"] = self._entry_hash(entry)
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.prev = entry["hash"]
        self.count += 1
        self._write_head()
        return entry

    def head(self):
        """(entries, last hash) as recorded in the head file, or None."""
        try:
            h = json.loads(self.head_path.read_text())
            return h["count"], h["hash"]
        except Exception:
            return None

    def verify(self) -> bool:
        """Replay the chain. False if a line was edited, removed, reordered or forged, or if lines are missing at the end."""
        prev, n = "GENESIS", 0
        lines = self.path.read_text().strip().splitlines() if self.path.exists() else []
        for line in lines:
            try:
                entry = json.loads(line)
                if entry["prev"] != prev:
                    return False
                h = entry.pop("hash")
            except Exception:
                return False
            if not hmac.compare_digest(self._entry_hash(entry), h):
                return False
            prev, n = h, n + 1
        if not lines and not self.head_path.exists():
            return True
        try:
            head = json.loads(self.head_path.read_text())
            if not hmac.compare_digest(self._mac(f"head:{head['count']}:{head['hash']}"), head["mac"]):
                return False
            return head["count"] == n and head["hash"] == prev
        except Exception:
            return False
