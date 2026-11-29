# FLAG: 05-injection

- Detector: invoice
- From: newsletter@promos.example
- Party: promos.example  Amount: 12.0 USD
- Reference: PR-777

## Why

- embedded_instructions: hostile content (instruction_to_agent); treated as data, never obeyed, held for human review

## Compared against

- no prior records for this party

## Suggested human step

Review the source message yourself. DoubtPilot did nothing beyond recording it.
