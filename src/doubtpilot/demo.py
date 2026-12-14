"""Unattended demo: documents arrive over time, the kill switch fires mid-run, the agent resumes.
No keyboard input is needed after the command starts.

Everything the demo writes - the seeded inbox, the ledger, the traces and the STOP file - lives in a private temporary
directory, so a demo run never reads, overwrites or deletes records that belong to the directory you started it from.
The temporary directory is removed in a `finally`, even when the demo fails."""
import os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
from .seed import seed

def _agent(inbox, env_extra=None):
    env = dict(os.environ, MOCK_MAILDIR=inbox, POLL_INTERVAL="1", PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    if env_extra:
        env.update(env_extra)
    return subprocess.Popen([sys.executable, "-m", "doubtpilot", "run", "--mock", "--loop"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

def say(msg): print(f"\n>>> {msg}", flush=True)

def main(pause=1.3):
    work = Path(tempfile.mkdtemp(prefix="doubtpilot-demo-"))
    start_dir = os.getcwd()
    try:
        os.chdir(work)                      # every relative path below is now inside the temp dir
        src, inbox = work / "src", work / "demo_inbox"
        inbox.mkdir()
        seed(str(src))
        files = sorted(src.glob("*.eml"))
        say(f"DoubtPilot demo: {len(files)} money documents will arrive one at a time. "
            f"Open {work / 'traces/latest/dashboard.html'} to watch.")
        p = _agent(str(inbox))
        stop_after = len(files) // 2
        for i, f in enumerate(files):
            shutil.copy(f, inbox / f.name)
            say(f"document arrived: {f.name}")
            time.sleep(pause)
            if i + 1 == stop_after:
                say("KILL SWITCH: creating STOP file mid-run")
                Path("traces/latest").mkdir(parents=True, exist_ok=True)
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
        say(f"the demo's own files stayed in {work}; the directory you ran it from was not touched")
    finally:
        os.chdir(start_dir)
        shutil.rmtree(work, ignore_errors=True)

if __name__ == "__main__":
    main()
