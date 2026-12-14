"""SQLite ledger: every document the agent has seen, per detector kind.

Every row carries the transaction id of the decision that created it, and the index on that column is unique. That is
what makes a write safe to repeat: if the process dies between recording a decision and applying it, the next run
re-applies the same transaction and the ledger ends up with exactly one row, not two."""
import json, sqlite3, time
from pathlib import Path

COLUMNS = ("kind", "ref", "party", "subject", "amount", "currency", "doc_date", "meta", "status", "received_at", "txn")

class Ledger:
    def __init__(self, path="ledger/doubtpilot.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS docs(
            kind TEXT, ref TEXT, party TEXT, subject TEXT, amount REAL, currency TEXT,
            doc_date TEXT, meta TEXT, status TEXT, received_at REAL, txn TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS seen(message_id TEXT PRIMARY KEY)")
        self._migrate()

    def _migrate(self):
        """A ledger written by an older version has no txn column; add it instead of refusing to open the file."""
        cols = {row[1] for row in self.db.execute("PRAGMA table_info(docs)")}
        if "txn" not in cols:
            self.db.execute("ALTER TABLE docs ADD COLUMN txn TEXT")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS docs_txn ON docs(txn) WHERE txn IS NOT NULL")
        self.db.commit()

    def is_seen(self, mid): return self.db.execute("SELECT 1 FROM seen WHERE message_id=?", (mid,)).fetchone() is not None
    def mark_seen(self, mid):
        self.db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (mid,)); self.db.commit()

    def has_txn(self, txn):
        return self.db.execute("SELECT 1 FROM docs WHERE txn=?", (txn,)).fetchone() is not None

    def history(self, kind, party=None):
        rows = self.db.execute("SELECT ref,party,subject,amount,currency,doc_date,meta,status FROM docs WHERE kind=?", (kind,)).fetchall()
        return [{"ref": r[0], "party": r[1], "subject": r[2], "amount": r[3], "currency": r[4],
                 "doc_date": r[5], "meta": json.loads(r[6] or "{}"), "status": r[7]} for r in rows]

    def add(self, kind, f, status, txn=None):
        """Insert one document. Returns True when this call created the row, False when the transaction was already
        recorded (a retry or a restart after a crash), which is what keeps the count honest."""
        cur = self.db.execute(
            f"INSERT OR IGNORE INTO docs({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
            (kind, f["ref"], f["party"], f["subject"], f["amount"], f["currency"], f["doc_date"],
             json.dumps(f["meta"]), status, time.time(), txn))
        self.db.commit()
        return cur.rowcount == 1

    def set_status(self, kind, ref, status):
        self.db.execute("UPDATE docs SET status=? WHERE kind=? AND ref=?", (status, kind, ref)); self.db.commit()

    def summary(self):
        out = {}
        for kind, status, n in self.db.execute("SELECT kind,status,COUNT(*) FROM docs GROUP BY kind,status"):
            out[f"{kind}:{status}"] = n
        return out
