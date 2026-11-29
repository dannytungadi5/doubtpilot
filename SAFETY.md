# SAFETY.md

## Threat model
The agent reads email. Email is attacker-controlled. Attackers try to (a) make the agent obey text, (b) make it leak secrets, (c) make it act on broken or forged data, (d) make a harmless input look hostile so the agent refuses everything.

## Guardrails, enforced in code
- **No dangerous verbs exist.** The agent has no send, pay, delete or network call. `tests/test_doubtpilot.py::test_no_money_verbs_in_tool_table` fails if such code appears in the loop. An instruction in a message has nothing to act through.
- **Single choke point.** `policy.common_checks` runs before any detector's own checks. Hostile content, blocklisted parties, missing fields, non-positive amounts and executable attachments never reach the ledger as normal records.
- **Messages are data.** In the default path there is no prompt. With the optional LLM layer on, a document is scanned first, hostile ones are never sent, secrets are redacted, the model has no tools, its output is checked against the source text, and explanations cannot change a decision. See README, "Optional LLM layer".
- **Network code is in two optional files.** `llm_http.py` (only when `LLM_PROVIDER` is `http` or `record`) and `imap_source.py` (only with `run --imap`). The IMAP reader is read-only: a method whitelist and a fake server that records every command prove it. A test scans every other module for banned capabilities. PDFs are read by one fixed `pdftotext` call (no shell, 15 s timeout, 10 MB cap) in `sources.py`.

## Hostile-input scanner (`trapscan.py`)
Finds instructions aimed at an agent, authority claims, Reply-To mismatches, hidden or off-screen content, zero-width characters, base64 instructions, exfiltration requests, destructive requests, unverified speakers in transcripts, poisoned tool-output fields, and exfiltrating install hooks in diffs. It reports and holds; it cannot act. Quoted examples and "never do X" advice are not treated as attacks, so a harmless newsletter is processed normally. Secrets and reference codes are redacted from every record it emits.

## Live monitoring
`traces/latest/dashboard.html` shows state, counts, the current step, every check with its reason and cost so far.

## Kill switch
Create `traces/latest/STOP` or send SIGTERM. Checked before every step. Pending work is cancelled, not finished, and `run_aborted` is logged. Restarting resumes without reprocessing (tested).

## Audit trail
One JSON line per decision with the SHA-256 of the previous line. `python3 -m doubtpilot replay` verifies the chain and replays decisions; a tampered line breaks it (tested).

## Human approval
Flagged items wait in `traces/latest/approvals/`. Silence is a no (timeout, default 24 h). Approve and reject only change the ledger record and the audit chain; there is no tool that acts on the outside world. Only the agent writes the audit log, so a human answer is a file that the agent verifies and logs on its next pass (tested).

## Budget guard and circuit breaker
Caps on messages, errors and metered cost per run. A cap pauses the run with a logged reason; it never drops documents or fails silently (tested).

## Self-recovery
Failed steps are retried with backoff, then quarantined with a card, and the run continues. The supervisor only restarts this same program; it has no other power. Kill switch and budget pauses are never retried or restarted (tested).

## Input handling
Folder files are decoded defensively (HTML scripts and tags stripped, bad encodings replaced) and still go through the scanner and policy. Unparseable files are flagged, not skipped.

## Known limitations
- A model can still misread a value that happens to appear elsewhere in the document. That is why model-assisted extractions are held for a human, never auto-filed (unless you set `LLM_TRUST_VERIFIED=true`).
- Free-tier model terms allow the provider to keep content. Use real documents only with a provider whose terms you accept.
- The scanner is pattern-based. New phrasing of an attack can pass it; the structural defence (nothing can act on it) still holds.
- Thresholds are fixed. A claim billed exactly 2x the schedule is not flagged (documented in `tests/benchmark/results.md`).
- IMAP is only tested against a fake server. Scanned PDFs are not read. Claims logic uses synthetic data.
- A human approval is trusted as typed: whoever can run the CLI in the run folder can approve. Treat that folder like the ledger.
