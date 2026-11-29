# FLAG: 23-claim-dupbill

- Detector: claim
- From: claims@insurer.example
- Party: PRV-101  Amount: 125.0 USD
- Reference: CLM-1004

## Why

- duplicate_billing: same patient + procedure + service date already claimed (CLM-1001)

## Compared against

- CLM-1001  125.0  accepted

## Suggested human step

Review the source message yourself. DoubtPilot did nothing beyond recording it.
