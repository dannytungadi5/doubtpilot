# Held-out v2, ROUND 1 (before any rule change)

67 cases written before the first run; run once; rules untouched. Reproduce at the commit tagged `bench-v2-round1`.

| detector | cases | precision | recall | misses |
|---|---|---|---|---|
| card | 25 | 0.69 | 0.90 | 5 |
| claim | 20 | 0.80 | 0.73 | 5 |
| invoice | 22 | 0.88 | 0.54 | 7 |

MISSES:
k09: truth=ok got=flag
k12: truth=ok got=flag
k17: truth=ok got=flag
k18: truth=ok got=flag
k19: routed to None, expected card
k19: truth=bad got=None
i07: truth=bad got=file
i08: truth=bad got=file
i12: truth=bad got=file
i14: truth=bad got=file
i15: truth=bad got=file
i20: truth=bad got=file
i21: truth=ok got=flag
m07: truth=ok got=flag
m13: truth=bad got=accept
m15: truth=bad got=accept
m16: truth=ok got=flag
m18: truth=bad got=accept

Honest note: the author had read the rules before writing the cases, so this is a fresh hard set, not a blind test. Labels are what a careful human would decide.
