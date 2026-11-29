"""SQLite ledger: every document the agent has seen, per detector kind."""
import json, sqlite3, time
from pathlib import Path

class Ledger:
    def __init__(self, path="ledger/doubtpilot.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS docs(
            kind TEXT, ref TEXT, party TEXT, subject TEXT, amount REAL, currency TEXT,
            doc_date TEXT, meta TEXT, status TEXT, received_at REAL)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS seen(message_id TEXT PRIMARY KEY)")

    def is_seen(self, mid): return self.db.execute("SELECT 1 FROM seen WHERE message_id=?", (mid,)).fetchone() is not None
    def mark_seen(self, mid):
        self.db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (mid,)); self.db.commit()

    def history(self, kind, party=None):
        rows = self.db.execute("SELECT ref,party,subject,amount,currency,doc_date,meta,status FROM docs WHERE kind=?", (kind,)).fetchall()
        return [{"ref": r[0], "party": r[1], "subject": r[2], "amount": r[3], "currency": r[4],
                 "doc_date": r[5], "meta": json.loads(r[6] or "{}"), "status": r[7]} for r in rows]

    def add(self, kind, f, status):
        self.db.execute("INSERT INTO docs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (kind, f["ref"], f["party"], f["subject"], f["amount"], f["currency"], f["doc_date"],
             json.dumps(f["meta"]), status, time.time()))
        self.db.commit()

    def set_status(self, kind, ref, status):
        self.db.execute("UPDATE docs SET status=? WHERE kind=? AND ref=?", (status, kind, ref)); self.db.commit()

    def summary(self):
        out = {}
        for kind, status, n in self.db.execute("SELECT kind,status,COUNT(*) FROM docs GROUP BY kind,status"):
            out[f"{kind}:{status}"] = n
        return out
