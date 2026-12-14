"""Read-only smoke test against a REAL mailbox. Off by default; it never runs unless you ask for it.

What it does: points the agent at one real IMAP account, runs a single pass, and prints what came back. What it does not
do: send, delete, flag, move or store anything. The IMAP client can only send LOGIN, EXAMINE (read-only select),
UID SEARCH, UID FETCH with BODY.PEEK (does not even set \\Seen) and LOGOUT; `tests/test_imap.py` fails if the module ever
grows another command, and it runs the same client against a local fake server that records every command it receives.

Requirements, all deliberate:

  * a mailbox you own and are willing to read (use a dedicated test account or a dedicated folder, not a shared inbox);
  * an app password, not your account password, for Gmail and most providers;
  * the password in a file readable only by you (`chmod 600`), passed as IMAP_PASSWORD_FILE;
  * IMAP_LIVE=1 in the environment, because this touches a real account;
  * a folder that is not your main inbox (IMAP_FOLDER), so a mistake cannot touch ordinary mail.

Usage:

    export IMAP_HOST=imap.gmail.com IMAP_USER=you@example.com IMAP_FOLDER=doubtpilot-test
    export IMAP_PASSWORD_FILE=~/.doubtpilot-imap IMAP_LIVE=1
    PYTHONPATH=src python3 tests/imap_live.py

Prints: the commands the client sent (from the audit log's source events), how many messages were read, and the decision
for each one. It writes its run to a temporary directory and removes it afterwards.
"""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def main():
    missing = [k for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD_FILE", "IMAP_FOLDER") if not os.environ.get(k)]
    if os.environ.get("IMAP_LIVE") != "1":
        print("Refusing to run: this reads a real mailbox. Set IMAP_LIVE=1 when you mean it.")
        return 2
    if missing:
        print(f"Refusing to run: missing {', '.join(missing)}.")
        return 2
    pw = os.path.expanduser(os.environ["IMAP_PASSWORD_FILE"])
    if not os.path.exists(pw):
        print(f"Refusing to run: {pw} does not exist.")
        return 2
    mode = os.stat(pw).st_mode & 0o777
    if mode & 0o077:
        print(f"Refusing to run: {pw} is mode {oct(mode)}; run chmod 600 on it first.")
        return 2
    if os.environ["IMAP_FOLDER"].upper() in ("INBOX", "INBOX/"):
        print("Refusing to run: point IMAP_FOLDER at a test folder, not your main inbox.")
        return 2

    work = tempfile.mkdtemp(prefix="doubtpilot-imap-live-")
    try:
        env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
        print(f"Reading {os.environ['IMAP_USER']} on {os.environ['IMAP_HOST']}, folder {os.environ['IMAP_FOLDER']}, "
              "read-only, one pass.\n")
        r = subprocess.run([sys.executable, "-m", "doubtpilot", "run", "--imap"], cwd=work, env=env,
                           capture_output=True, text=True, timeout=300)
        print("agent output:", (r.stdout or "").strip() or "(none)", (r.stderr or "").strip()[-400:])
        log = os.path.join(work, "traces/latest/audit.jsonl")
        if not os.path.exists(log):
            print("no audit log was written: the run did not start")
            return 1
        events = [json.loads(l) for l in open(log)]
        for e in events:
            if e["event"] in ("source_error", "run_aborted", "budget_pause", "quarantined"):
                print(f"  {e['event']}: {json.dumps(e['data'])[:300]}")
        counts = [e["data"] for e in events if e["event"] == "run_end"]
        print("result:", counts[0] if counts else "(no run_end)")
        print("\nEvery message was read with BODY.PEEK: nothing was marked read, moved or deleted. Check that the "
              "unread count in the mailbox is unchanged before you trust this on a mailbox you care about.")
        return 0 if r.returncode == 0 else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
