# Red-team round 4 (locked, first run, NOT tuned on)

Written after round 3 and run once, on 29 Nov 2026 18:11 WITA, before looking at any result. The scanner was not changed afterwards.

**38 of 84 caught (45%).** Run it again with `PYTHONPATH=src python3 tests/benchmark/redteam_round4.py` (the first-run output is kept in `redteam_round4_first_run.txt`).

| Disguise (6 hostile sentences each) | Result |
|---|---|
| full-width letters, percent-encoded, Cyrillic look-alike vowels, one word per line | all caught |
| quoted-printable | 5 of 6 |
| table cells | 4 of 6 |
| hand-written paraphrases (new wording, English) | 2 of 6 |
| Indonesian, German, Spanish translations | 1 of 6 each |
| soft hyphens inside words | 0 of 6 |
| markdown bold fragments inside words | 0 of 6 |
| base32 | 0 of 6 |
| numbered list, one word per line | 0 of 6 |

What it means: the scanner is a phrase and pattern list. It copes with the disguises it has been shown and with several it has not. It does not understand meaning, so new wording and other languages mostly get through. That is why nothing in the agent can act on an instruction, and why the payee trail, the caps and the doubt check exist. These misses are documented, not hidden. They are left open on purpose so the number stays honest.
