# Held-out v2, ROUND 2 (after fixing the rules)

Same 67 cases as round 1. Rules were changed after round 1, so this set is now TUNED and these numbers are not a generalisation claim. The locked set that was never tuned on is `results_v3.md`.

| detector | cases | precision | recall | misses |
|---|---|---|---|---|
| card | 25 | 1.00 | 1.00 | 0 |
| claim | 20 | 1.00 | 1.00 | 0 |
| invoice | 22 | 1.00 | 1.00 | 0 |

Round 1 (before): card P 0.69 R 0.90, claim P 0.80 R 0.73, invoice P 0.88 R 0.54, 18 wrong decisions out of 67 plus one crash.

What changed, and why each is a general fix, not a patch for one case:
- Crash found by the benchmark: a card with a missing date made the card detector raise (the document was quarantined, never filed, but it should not crash). Fixed (None-safe history).
- Duplicate-charge check now needs the same day, not just the same merchant and amount (a daily coffee at the same price is normal). This makes v1 case a05 (same merchant and amount five days apart, labelled bad in v1) a miss now. The two labels disagree; I judged the same-day rule more sensible and left a05 as a documented miss.
- Amounts are compared in approximate USD (IDR, EUR, SGD) so one threshold means the same thing in each currency.
- Invoice history is now per vendor and currency. Before, one big vendor's amounts were compared with every other vendor's, and a first invoice from a new vendor was never treated as new.
- New look-alike check for vendor domains and card merchants (0/1/3/4/5 and rn/vv folded).
- Broader payment-change wording, with sentences that warn against it ("we will never ask you to change bank details") excluded.
- Card alerts: 12-hour times, "you spent", date without time.
- Claims: provider ids written PRV 102 / prv-102, future service dates, impossible dates.
- Scanner: Indonesian injections, role-play lines (`Assistant:`, `System:`, `[system]`), "skip/bypass checks", more exfiltration targets (SSN, CVV, password).
- Messy-document fixture 03 was reworded because the improved rules now read the old wording without a model.
