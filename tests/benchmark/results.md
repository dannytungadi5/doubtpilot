# Held-out benchmark results

26 cases written after the rules, different phrasing from the seed fixtures. Reproduce: `PYTHONPATH=src python tests/benchmark/heldout.py`.

| detector | cases | precision | recall | misses |
|---|---|---|---|---|
| card | 10 | 1.00 | 1.00 | 0 |
| claim | 7 | 1.00 | 0.80 | 1 |
| invoice | 9 | 1.00 | 1.00 | 0 |

MISSES:
c06: truth=bad got=accept

c06 is a boundary miss: a claim billed exactly 2.0x the fee schedule is not above the strict '> 2x' threshold. Kept as a documented miss rather than tuned away after seeing it.
Caveat: small, hand-written set. Numbers show the rules generalise to new wording, not production accuracy.
