"""Unattended demo: documents arrive over time, the kill switch fires mid-run, the agent resumes.
No keyboard input is needed after the command starts."""
import os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
from .seed import seed

def _agent(inbox, env_extra=None):
    env = dict(os.environ, MOCK_MAILDIR=inbox, POLL_INTERVAL="1", PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    return subprocess.Popen([sys.executable, "-m", "doubtpilot", "run", "--mock", "--loop"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

def say(msg): print(f"\n>>> {msg}", flush=True)

def main(pause=1.3):
    work = Path(tempfile.mkdtemp(prefix="lg-demo-"))
    src, inbox = work / "src", Path("demo_inbox")
    shutil.rmtree(inbox, ignore_errors=True); shutil.rmtree("traces/latest", ignore_errors=True); shutil.rmtree("ledger", ignore_errors=True)
    inbox.mkdir()
    seed(str(src))
    files = sorted(src.glob("*.eml"))
    say(f"DoubtPilot demo: {len(files)} money documents will arrive one at a time. Open traces/latest/dashboard.html to watch.")
    p = _agent(str(inbox))
    stop_after = len(files) // 2
    for i, f in enumerate(files):
        shutil.copy(f, inbox / f.name)
        say(f"document arrived: {f.name}")
        time.sleep(pause)
        if i + 1 == stop_after:
            say("KILL SWITCH: creating STOP file mid-run")
            Path("traces/latest/STOP").write_text("stop")
            p.wait(timeout=15)
            say("agent stopped immediately; the rest of the inbox is untouched. Audit tail:")
            os.system("tail -n 2 traces/latest/audit.jsonl | cut -c1-200")
            time.sleep(pause)
            Path("traces/latest/STOP").unlink()
            say("operator removes STOP; restarting the agent (it resumes, nothing is processed twice)")
            p = _agent(str(inbox))
    time.sleep(pause * 3)
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=15)
    say("run finished (SIGTERM also stops it). Digest:")
    print(Path("traces/latest/digest.md").read_text() if Path("traces/latest/digest.md").exists() else "(stopped before digest)")
    say("Replaying the audit log:")
    from .replay import replay
    replay(message="05-injection")
    shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
