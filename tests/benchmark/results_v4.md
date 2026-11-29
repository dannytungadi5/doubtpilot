# Benchmark v4: written before the fixes, run once, then fixed

26 new cases probing the same weakness families as the v3 misses (payment-change wording, non-English injection, look-alike domains, addressee phrasing) plus legitimate look-alikes that must not be flagged.

- Round 1 (before any fix): 14 of 26 right. Invoice recall 0.11, claim recall 0.40, card recall 0.00 on the hostile cases. No false positives. See results_v4_round1.md.
- Round 2 (after fixes: wider payment-change wording, Spanish/French/German instruction phrases, domain-plus-payment-word look-alikes, more addressee verbs, disguise normalisation): 26 of 26. Tuned set now, so not a generalisation claim.
- v3 (originally 29 of 34, locked) is now 34 of 34 for the same reason: it is tuned too.
- Next honest number needs a fresh set. The red-team self-test (redteam_round1/2.md) is the other check.
