"""Read-only IMAP source. Off by default; turn it on with `run --imap`.

Read-only by construction: the only IMAP commands this module can send are LOGIN, EXAMINE (select read-only),
UID SEARCH, UID FETCH with BODY.PEEK (does not even set the \\Seen flag) and LOGOUT. There is no STORE,
EXPUNGE, DELETE, COPY, APPEND or SMTP code here, and tests/test_imap.py checks both the source and the
commands a fake server actually receives. The password comes from the environment and is never logged.
"""
import imaplib
from .mailbox import Message
from .sources import parse_eml_bytes

MAX_BYTES = 5_000_000

def read_imap(cfg) -> list:
    cls = imaplib.IMAP4_SSL if cfg.imap_ssl else imaplib.IMAP4
    conn = cls(cfg.imap_host, cfg.imap_port, timeout=20)
    out = []
    try:
        conn.login(cfg.imap_user, cfg.imap_password)
        typ, _ = conn.select(cfg.imap_folder, readonly=True)       # sends EXAMINE
        if typ != "OK":
            raise imaplib.IMAP4.error(f"cannot open folder {cfg.imap_folder}")
        validity = (conn.response("UIDVALIDITY")[1] or [b"0"])[0]
        validity = validity.decode() if isinstance(validity, bytes) else str(validity)
        typ, data = conn.uid("SEARCH", None, "ALL")
        uids = (data[0] or b"").split()[-cfg.imap_max:]
        for uid in uids:
            u = uid.decode()
            typ, parts = conn.uid("FETCH", u, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            if typ != "OK" or not raw or len(raw) > MAX_BYTES:
                out.append(Message(f"imap-{validity}-{u}", "imap", f"unreadable message uid {u}", "", []))
                continue
            out.append(parse_eml_bytes(raw, f"imap-{validity}-{u}"))
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass
    return out
