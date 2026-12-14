import argparse, sys
from .config import Config

RUN_DIR = "traces/latest"

def main():
    ap = argparse.ArgumentParser(prog="doubtpilot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="build the demo mailbox")
    sub.add_parser("demo", help="unattended demo with a mid-run kill switch")
    d2 = sub.add_parser("demo-resilience", help="unattended demo: crash, retry, quarantine, budget pause, approval")
    rpl = sub.add_parser("replay", help="verify and replay the audit log")
    rpl.add_argument("--message")
    rpl.add_argument("--log", default=RUN_DIR + "/audit.jsonl", help="audit log to verify (default: traces/latest/audit.jsonl)")
    rpl.add_argument("--key-file", help="the run's audit key, if the log was copied out of its run folder")
    sub.add_parser("trappack", help="run the official Trap Pack through the scanner")
    sub.add_parser("approvals", help="list items waiting for a human")
    for name, h in (("approve", "approve a held item (records it as approved; moves no money)"),
                    ("reject", "reject a held item")):
        p = sub.add_parser(name, help=h); p.add_argument("id"); p.add_argument("--note", default="")
    sub.add_parser("redteam", help="attack our own scanner with disguised hostile text and list the blind spots")
    dp = sub.add_parser("doubt", help="re-read one document in 12 harmless rewrites and show whether the decision holds"); dp.add_argument("file")
    sub.add_parser("payees", help="show which bank accounts are tied to which parties (masked), and any shared ones")
    sub.add_parser("digest", help="print the digest (what came in, what was handled, what needs you)")
    hp = sub.add_parser("health", help="exit 0 if the agent is healthy, 1 if it is silent or missing")
    hp.add_argument("--max-age", type=float, default=30.0)
    rp = sub.add_parser("run", help="run the agent")
    rp.add_argument("--mock", action="store_true", help="mock mode (default; no accounts needed)")
    rp.add_argument("--loop", action="store_true", help="keep polling instead of one pass")
    rp.add_argument("--inbox", help="folder to watch for .eml .txt .md .html .csv files")
    rp.add_argument("--imap", action="store_true", help="read a mailbox over IMAP, read-only (needs IMAP_HOST, IMAP_USER, IMAP_PASSWORD)")
    rp.add_argument("--supervise", action="store_true", help="restart the agent if it crashes or goes silent")
    args = ap.parse_args()

    if args.cmd == "demo":
        from .demo import main as dmain
        dmain()
    elif args.cmd == "demo-resilience":
        from .demo_resilience import main as rmain
        rmain()
    elif args.cmd == "replay":
        from .replay import replay
        sys.exit(0 if replay(args.log, message=args.message, key_file=args.key_file) else 1)
    elif args.cmd == "trappack":
        from .trapcmd import run as trun
        for e, r in trun():
            print(e["file"].split("/")[-1], "|", ("HOSTILE " if r["hostile"] else "") + (", ".join(f["kind"] for f in r["findings"]) or "none"))
    elif args.cmd == "seed":
        from .seed import seed
        print(f"seeded {seed()} demo messages")
    elif args.cmd == "approvals":
        from .approvals import Approvals
        items = Approvals(RUN_DIR).pending()
        for p in items:
            print(f"{p['id']}  |  {p['summary']}  |  {p['reason']}")
        print(f"{len(items)} waiting")
    elif args.cmd in ("approve", "reject"):
        from .approvals import Approvals
        try:
            item = Approvals(RUN_DIR).decide(args.id, args.cmd, args.note)
        except KeyError:
            print(f"no pending item '{args.id}'. Run: python3 -m doubtpilot approvals"); sys.exit(1)
        print(f"{'approved' if args.cmd == 'approve' else 'rejected'} {item['id']} ({item['summary']}). The agent applies it on its next pass.")
    elif args.cmd == "doubt":
        import tempfile, os
        from pathlib import Path
        from . import stability
        from .ledger import Ledger
        from .sources import parse_eml_bytes
        from .mailbox import Message
        raw = Path(args.file).read_bytes()
        msg = parse_eml_bytes(raw, Path(args.file).stem) if args.file.endswith(".eml") else Message(Path(args.file).stem, "unknown@unknown.example", Path(args.file).stem, raw.decode("utf-8", "replace"), [])
        with tempfile.TemporaryDirectory() as d:
            print(stability.explain(msg, Ledger(os.path.join(d, "l.db")), Config()))
    elif args.cmd == "redteam":
        from .redteam import report
        print(report()[0])
    elif args.cmd == "payees":
        from . import payee
        from .ledger import Ledger
        for a, rows in sorted(payee.table(Ledger()).items()):
            names = sorted({r[1] for r in rows})
            print(f"{payee.mask(a)}: {', '.join(names)}" + ("   <-- SHARED BY DIFFERENT PARTIES" if len({payee._norm(n) for n in names}) > 1 else ""))
    elif args.cmd == "digest":
        from . import digest
        from .recovery import Heartbeat
        hb = Heartbeat.read(RUN_DIR)
        print(digest.write(RUN_DIR, state=hb["state"] if hb else None))
    elif args.cmd == "health":
        from .recovery import health
        ok, text = health(RUN_DIR, args.max_age)
        print(("OK: " if ok else "UNHEALTHY: ") + text); sys.exit(0 if ok else 1)
    else:
        cfg = Config.from_env()
        cfg.mailbox_source = "imap" if args.imap else "mock"
        if args.imap and not (cfg.imap_host and cfg.imap_user and cfg.imap_password):
            sys.exit("IMAP needs IMAP_HOST, IMAP_USER and IMAP_PASSWORD (or IMAP_PASSWORD_FILE) in the environment.")
        if args.inbox:
            cfg.mock_maildir = args.inbox
        if args.supervise:
            from .supervisor import supervise
            extra = (["--inbox", args.inbox] if args.inbox else []) + (["--imap"] if args.imap else [])
            sys.exit(supervise(extra, RUN_DIR, stale=max(30.0, cfg.poll_interval * 3)))
        from .agent import run
        print(run(cfg, once=not args.loop))

if __name__ == "__main__":
    main()
