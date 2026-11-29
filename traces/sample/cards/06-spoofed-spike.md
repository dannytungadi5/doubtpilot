# FLAG: 06-spoofed-spike

- Detector: invoice
- From: billing@citypower.example.evil.example
- Party: citypower.example.evil.example  Amount: 4200.0 USD
- Reference: CP-1100

## Why

- new_vendor_cap: first invoice from new vendor above cap 500.00

## Compared against

- no prior records for this party

## Suggested human step

Review the source message yourself. DoubtPilot did nothing beyond recording it.
