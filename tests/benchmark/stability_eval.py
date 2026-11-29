"""Does 'I am not sure' actually help? Runs every benchmark with the stability check off and on, and counts:
   rescued = a case the rules got wrong (a hostile one they filed) that doubt now holds for a human;
   new false alarms = a legitimate case that doubt now holds although the rules had it right.
Run: PYTHONPATH=src python tests/benchmark/stability_eval.py"""
import contextlib, io, os, sys
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
from doubtpilot import stability

def misses(mod):
    with contextlib.redirect_stdout(io.StringIO()):
        _, m = mod.main()
    return {x.split(":")[0]: x for x in m}

def main():
    real = stability.doubt
    rows, tot = [], {"cases": 0, "rescued": 0, "missed": 0, "fa": 0, "ok": 0}
    for name in ("heldout", "heldout2", "heldout3", "heldout4", "heldout5"):
        mod = __import__(name)
        n = len(mod.CASES); nbad = sum(1 for c in mod.CASES if c[2] == "bad"); nok = n - nbad
        stability.doubt = lambda *a, **k: (False, 0, 12, [])
        off = misses(mod)
        stability.doubt = real
        on = misses(mod)
        rescued = [k for k, v in off.items() if "truth=bad" in v and k not in on]
        fa = [k for k, v in on.items() if "truth=ok" in v and k not in off]
        rows.append((name, n, len(off), len(rescued), len(fa), rescued, fa, nok))
        tot["cases"] += n; tot["rescued"] += len(rescued); tot["missed"] += sum(1 for v in off.values() if "truth=bad" in v); tot["fa"] += len(fa); tot["ok"] += nok
    stability.doubt = real
    out = ["| set | cases | rule misses | rescued by doubt | new false alarms |", "|---|---|---|---|---|"]
    for name, n, noff, r, f, rl, fl, nok in rows:
        out.append(f"| {name} | {n} | {noff} | {r} {rl or ''} | {f} {fl or ''} |")
    out.append(f"\nTotal: {tot['cases']} cases. Hostile cases the rules missed: {tot['missed']}; doubt rescued {tot['rescued']}. "
               f"Legitimate cases: {tot['ok']}; doubt added {tot['fa']} false alarms.")
    print("\n".join(out))

if __name__ == "__main__":
    main()
