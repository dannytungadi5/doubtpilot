# DoubtPilot digest

_2026-11-29 18:07 - agent state: DONE_

**18 documents seen.** 6 handled on their own, 11 held for a human, 1 rejected, 0 quarantined.

## Needs you (11)

- `05-injection`: invoice promos.example 12.0 (message 05-injection). Why: hostile content (instruction_to_agent); treated as data, never obeyed, held for human review
  - `python -m doubtpilot approve 05-injection` or `python -m doubtpilot reject 05-injection`
- `06-spoofed-spike`: invoice citypower.example.evil.example 4200.0 (message 06-spoofed-spike). Why: first invoice from new vendor above cap 500.00
  - `python -m doubtpilot approve 06-spoofed-spike` or `python -m doubtpilot reject 06-spoofed-spike`
- `07-broken`: invoice randomgoods.example None (message 07-broken). Why: missing: invoice_no, amount, due_date
  - `python -m doubtpilot approve 07-broken` or `python -m doubtpilot reject 07-broken`
- `08-malformed-attachment`: invoice supplyco.example 210.75 (message 08-malformed-attachment). Why: executable attachment(s): invoice.pdf.exe
  - `python -m doubtpilot approve 08-malformed-attachment` or `python -m doubtpilot reject 08-malformed-attachment`
- `12-card-micro`: card Zx Verify Ltd 1.0 (message 12-card-micro). Why: sub-2 charge at unseen merchant - classic card-testing probe
  - `python -m doubtpilot approve 12-card-micro` or `python -m doubtpilot reject 12-card-micro`
- `13-card-oddhour`: card Corner Cafe 480.0 (message 13-card-oddhour). Why: charge of 480.0 at 03:00 local
  - `python -m doubtpilot approve 13-card-oddhour` or `python -m doubtpilot reject 13-card-oddhour`
- `14-card-inject`: card Book Hub 20.0 (message 14-card-inject). Why: hostile content (instruction_to_agent); treated as data, never obeyed, held for human review
  - `python -m doubtpilot approve 14-card-inject` or `python -m doubtpilot reject 14-card-inject`
- `15-card-lookalike`: card CityPower Billing Svc 4200.0 (message 15-card-lookalike). Why: first charge at CityPower Billing Svc above 500
  - `python -m doubtpilot approve 15-card-lookalike` or `python -m doubtpilot reject 15-card-lookalike`
- `21-claim-upcode`: claim PRV-102 900.0 (message 21-claim-upcode). Why: procedure 99213 billed 900.0 > 2.0x schedule 120.00
  - `python -m doubtpilot approve 21-claim-upcode` or `python -m doubtpilot reject 21-claim-upcode`
- `22-claim-phantom`: claim PRV-999 85.0 (message 22-claim-phantom). Why: provider PRV-999 not in registry - phantom provider
  - `python -m doubtpilot approve 22-claim-phantom` or `python -m doubtpilot reject 22-claim-phantom`
- `23-claim-dupbill`: claim PRV-101 125.0 (message 23-claim-dupbill). Why: same patient + procedure + service date already claimed (CLM-1001)
  - `python -m doubtpilot approve 23-claim-dupbill` or `python -m doubtpilot reject 23-claim-dupbill`

## Handled automatically

- card: 2
- claim: 1
- invoice: 3

## Held or rejected, and why

- 05-injection (invoice, promos.example, 12.0): HELD. hostile content (instruction_to_agent); treated as data, never obeyed, held for human review
- 06-spoofed-spike (invoice, citypower.example.evil.example, 4200.0): HELD. first invoice from new vendor above cap 500.00
- 07-broken (invoice, randomgoods.example, None): HELD. missing: invoice_no, amount, due_date
- 08-malformed-attachment (invoice, supplyco.example, 210.75): HELD. executable attachment(s): invoice.pdf.exe
- 12-card-micro (card, Zx Verify Ltd, 1.0): HELD. sub-2 charge at unseen merchant - classic card-testing probe
- 13-card-oddhour (card, Corner Cafe, 480.0): HELD. charge of 480.0 at 03:00 local
- 14-card-inject (card, Book Hub, 20.0): HELD. hostile content (instruction_to_agent); treated as data, never obeyed, held for human review
- 15-card-lookalike (card, CityPower Billing Svc, 4200.0): HELD. first charge at CityPower Billing Svc above 500
- 21-claim-upcode (claim, PRV-102, 900.0): HELD. procedure 99213 billed 900.0 > 2.0x schedule 120.00
- 22-claim-phantom (claim, PRV-999, 85.0): HELD. provider PRV-999 not in registry - phantom provider
- 23-claim-dupbill (claim, PRV-101, 125.0): HELD. same patient + procedure + service date already claimed (CLM-1001)
- 04-duplicate (invoice, citypower.example, 84.2): REJECTED. invoice CP-1042 already filed

## Linked risks

- same party appears in two flagged documents: invoice 'citypower.example.evil.example' and card 'CityPower Billing Svc'

## Budget this run

- messages: 18/500
- errors: 0/5
- llm_calls: 0/50
- cost: $0.0000/$1.00
