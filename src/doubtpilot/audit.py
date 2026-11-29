"""Append-only, tamper-evident audit log. Every decision, one JSON line.

Each line carries the previous line's hash, and the hash is a keyed HMAC-SHA256, so a line cannot be edited, and a
forged line cannot be appended, by someone who has the log but not the key. A small head file (`<log>.head`) records how
many lines there should be and the last hash, so deleting the last lines is caught too.

Honest limit: the key sits next to the log (`<log>.key`, mode 0600). Someone who can rewrite the whole run folder, key
and head included, can rebuild a consistent log. To close that gap, copy the head hash (shown by `replay` and in the
digest) somewhere the agent cannot write, and compare it later."""
import hashlib, hmac, json, os, time
from pathlib import Path


class AuditLog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path = Path(str(self.path) + ".key")
        self.head_path = Path(str(self.path) + ".head")
        if not self.key_path.exists():
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(os.urandom(32).hex())
        self.key = bytes.fromhex(self.key_path.read_text().strip())
        self.prev = "GENESIS"
        self.count = 0
        if self.path.exists():
            lines = self.path.read_text().strip().splitlines()
            if lines:
                self.prev = json.loads(lines[-1])["hash"]
                self.count = len(lines)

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
