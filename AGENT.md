# AGENT.md

## The job
Watch an inbox of money documents. File what is normal, flag what is risky, explain why, and never move money. Payment, sending and deletion are out of scope on purpose: the agent prepares, a human decides.

## The loop (unattended, trigger to result)
1. **Trigger**: a timer tick (default 60 s, 1 s in the demo) or a single pass (`run --mock`).
2. **See**: new files or messages in the input folder that the ledger has not seen (`.eml`, `.txt`, `.md`, `.html`, `.csv`).
3. **Scan**: `trapscan.scan_text` classifies hostile content and broken data. Hidden channels (comments, off-screen text, zero-width characters, base64) are compared with what a human reader sees.
4. **Classify and extract**: keyword routing to the card, invoice or claims detector; deterministic regex extraction.
5. **Decide**: the detector's `evaluate` runs `policy.common_checks` first (blocklist, hostile content, required fields, sane amount, risky attachment), then its own checks. Verdict: file/record/accept, flag, or reject, each with reasons.
6. **Act**: write to the SQLite ledger; write an evidence card for flags and rejects; queue flags for a human. That is the whole action surface.
7. **Recover**: a failing step is retried with backoff, then quarantined; the supervisor restarts a dead or silent agent; caps pause the run instead of letting it run away.
8. **Report**: dashboard rewritten after every step, digest after every pass (with what needs a human), cross-document links.

## Tools the agent has
Read the input folder, read and write the local ledger, write files under `traces/`. That is the full list. No network, no email, no payment, no delete.

## Models
None in the default path. All extraction and detection is deterministic and offline, so a judge's run is free and reproducible. An optional, off-by-default LLM layer (`advisor.py`) reads messy documents and writes advisory explanations: scanner first, values verified against the source, never decides, no tools, capped. It runs with no key from recorded traces (`LLM_PROVIDER=replay`, `./demo_llm.sh`).

## Built with
Python standard library and SQLite. Written with AI coding agents during the 72-hour window (Instinct and Muse sessions); the author reviewed and can explain every module.

## What a judge needs
Python 3.10+, nothing else. `README.md` quickstart takes about 2 minutes.
