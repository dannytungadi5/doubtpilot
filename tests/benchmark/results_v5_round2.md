# Benchmark v5 round 2 (after fixes made because of round 1)

Round 1 (locked, results_v5_round1.md): rules only 13 of 25, with the stability check 16 of 25.
Fixes made because of it: "Subtotal" is no longer read as the total; a document naming more than one amount, correcting or replacing another document, listing several procedure codes or providers, or listing several card charges is held for a human. The stability check also exposed a real bug on the existing sets: the card parser only worked for mixed-case merchant names (an ALL CAPS bank alert was not understood). Fixed.

Round 2: 24 of 25 right. The remaining "miss" (s04: Subtotal 100, Tax 11, Total 111) is now read correctly as 111, so filing it is arguably right and the round 1 label was the questionable part. v5 is a tuned set now, not a generalisation claim.

Stability check on all 178 benchmark cases (stability_results.md): after the fixes it rescues 1 case the rules would have filed and adds 0 false alarms on 82 legitimate cases. Honest summary: the check is a fragility detector. It found one real bug and rescued 3 of 12 on the first messy set; it does not catch a document that every rewrite misreads the same way.
