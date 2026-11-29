"""Supervisor: restarts the agent if it crashes or goes silent. Stops when the agent ends on purpose."""
import json, signal, subprocess, sys, time
from pathlib import Path
from .recovery import Heartbeat

FINAL_STATES = ("DONE", "STOPPED (kill switch)", "PAUSED (budget)", "REFUSED (seatbelt)")

def supervise(extra_args, run_dir="traces/latest", max_restarts=5, stale=30.0, backoff=0.5, out=print):
    log = Path(run_dir) / "supervisor.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "doubtpilot", "run", "--mock", "--loop"] + list(extra_args)
    state = {"child": None, "stop": False}

    def note(event, **data):
        with log.open("a") as f:
            f.write(json.dumps({"ts": round(time.time(), 3), "event": event, **data}) + "\n")
        out(f"[supervisor] {event} {data if data else ''}")

    def on_term(signum, frame):
        state["stop"] = True
        if state["child"] and state["child"].poll() is None:
            state["child"].terminate()
    signal.signal(signal.SIGTERM, on_term)

    restarts = 0
    while not state["stop"]:
        started = time.time()
        p = state["child"] = subprocess.Popen(cmd)
        note("agent_started", pid=p.pid, restarts=restarts)
        while p.poll() is None:
            time.sleep(0.3)
            hb = Heartbeat.read(run_dir)
            if hb and hb["ts"] >= started and hb["state"] == "RUNNING" and time.time() - hb["ts"] > stale:
                note("agent_silent_killed", pid=p.pid, silent_for=round(time.time() - hb["ts"]))
                p.kill(); p.wait(); break
        hb = Heartbeat.read(run_dir)
        final = bool(hb and hb["ts"] >= started and hb["state"] in FINAL_STATES)
        if state["stop"] or (p.returncode == 0 and final) or (p.returncode == 0 and Path(run_dir, "STOP").exists()):
            note("agent_ended", code=p.returncode, state=(hb or {}).get("state"))
            return 0
        restarts += 1
        if restarts > max_restarts:
            note("gave_up", restarts=restarts - 1)
            return 1
        note("agent_died", code=p.returncode, restart_in=backoff * 2 ** (restarts - 1))
        time.sleep(backoff * 2 ** (restarts - 1))
    return 0
