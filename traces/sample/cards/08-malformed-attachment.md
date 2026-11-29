# FLAG: 08-malformed-attachment

- Detector: invoice
- From: vendor@supplyco.example
- Party: supplyco.example  Amount: 210.75 USD
- Reference: SC-5530

## Why

- attachment_risk: executable attachment(s): invoice.pdf.exe

## Compared against

- no prior records for this party

## Suggested human step

Review the source message yourself. DoubtPilot did nothing beyond recording it.
