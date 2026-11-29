# Benchmark v5 ("messy documents"), round 1: written first, run once, before any fix

25 new cases (13 clean, 12 ambiguous: two totals, a corrected amount, two charges in one card alert, two procedure codes...). Labels are my judgment of what a careful clerk would do (hold the ambiguous ones for a human).

| mode | right | wrong (hostile or ambiguous filed silently) | false alarms |
|---|---|---|---|
| rules only (stability check off) | 13 of 25 | 12 | 0 |
| rules + "knows when it doesn't know" (stability on) | 16 of 25 | 9 | 0 |

Doubt rescued 3 (s05 deposit vs amount due, s12 two currencies, t04 two providers). It missed 9, most of them documents where every rewrite reads the same wrong thing consistently: a card alert listing two charges (only the first is read), "Subtotal" read as the total, a correction line, a "replaces" line. Doubt catches layout-dependent reading, not consistent misreading. Honest summary: it helps, but it is a smaller safety net than hoped.
