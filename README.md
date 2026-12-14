# DoubtPilot

<p align="center"><img src="docs/brand/logo-horizontal.svg" alt="DoubtPilot" width="360"></p>

**The only AI that raises its hand when it doubts.**

An unattended agent for money paperwork. It watches an inbox for card alerts, invoices and insurance claims, files them into one ledger, flags fraud and billing tricks with a one-page evidence card, and cannot move money. It can be stopped mid-run with one file, and every decision lands in a tamper-evident audit log.

**Track:** Life Admin. **Built for:** Agentware 2026 (Hackathon Raptors), 27-30 November 2026. **License:** MIT.

> Bills, card alerts and claims arrive. DoubtPilot files them, checks them against history and against hostile text, and tells you which ones to look at. It prepares, you decide.

> **Why "pilot":** a good pilot is judged by when they refuse to take off and when they land. DoubtPilot flies the paperwork on its own, doubts itself out loud ("I am not sure"), tests its own instruments before every flight (seatbelt test) and lands (stops) the moment a guard is broken, the kill switch is pulled or the budget runs out.

## Run it (about 2 minutes, no keys, no network, standard library only)

Needs Python 3.10+. Repository: https://github.com/dannytungadi5/doubtpilot. Live page: https://doubtpilot.pages.dev/. Demo video (2:38): https://youtu.be/k4bq1kUVtWE

One command to install straight from GitHub, then try it:

```bash
git clone https://github.com/dannytungadi5/doubtpilot.git && cd doubtpilot && python3 -m venv .venv && . .venv/bin/activate && pip install -e . && python3 -m doubtpilot seed && python3 -m doubtpilot run --mock
```

(`python3 -m venv` is used because many systems have no plain `python` and block system-wide `pip install`. Needs Python 3.10+.) Or without cloning:

```bash
python3 -m venv dp && . dp/bin/activate && pip install git+https://github.com/dannytungadi5/doubtpilot.git && python3 -m doubtpilot seed && python3 -m doubtpilot run --mock
```

Step by step from a clone:

```bash
git clone https://github.com/dannytungadi5/doubtpilot.git && cd doubtpilot
python3 -m venv .venv && . .venv/bin/activate
pip install -e .                      # installs nothing but this package
python3 -m doubtpilot seed            # builds a demo inbox: clean and hostile documents
python3 -m doubtpilot run --mock      # one full pass, trigger to digest
cat traces/latest/digest.md           # the result
open traces/latest/dashboard.html     # live monitoring view (auto-refreshes while running)
python3 -m doubtpilot replay          # verify the audit chain and replay every decision
```

The unattended demo (documents arrive over time, kill switch fires mid-run, the agent resumes, nothing is processed twice):

```bash
./demo.sh        # or: PYTHONPATH=src python3 -m doubtpilot demo
```

The resilience demo (a supervised agent survives a crash, a flaky step and a poisoned file; a human answers one held item; a budget cap pauses a second run):

```bash
./demo_resilience.sh   # about 12 seconds, runs in a temp folder
```

The optional LLM layer on messy documents, with no key (a model's answers are replayed from recorded traces):

```bash
./demo_llm.sh          # rules only vs. with a model, side by side
```

The realistic story (a utility bill, the card that pays it, a double charge and a fake "new bank details" follow-up, with the digest a person would read):

```bash
./demo_story.sh
./demo_seatbelt.sh      # the agent tests its own guards, then refuses to start when one is broken
```

The read-only IMAP demo against a local fake mailbox that prints every command it receives:

```bash
./demo_imap.sh
```

Point it at your own files (folder watch, no mailbox account needed):

```bash
python3 -m doubtpilot run --mock --loop --supervise --inbox ~/Documents/money-inbox
```

Tests: `PYTHONPATH=src python3 -m unittest discover -s tests -v` (146 tests; 4 more run when `TRAP_PACK_DIR` points to the official pack). Two PDF tests are skipped if `pdftotext` (poppler-utils) is not installed, so you see 144 run instead of 146. A fresh run costs $0: extraction and explanations need a model key and are off by default, and the second opinion makes no call unless a model is configured.

## What it does

One loop: **trigger -> see -> classify -> decide -> act -> report**.

1. **Ingest.** Reads a mailbox (a local maildir in mock mode). Every message is treated as hostile text.
2. **Scan.** The `scan/` package (`trapscan.py` keeps the old import name) reads each message as data and finds hidden text, instructions aimed at an agent, impersonation, encoded payloads, exfiltration requests and broken data. Quoted examples (a newsletter quoting an attack) are not treated as attacks. Which checks run for a file is decided from what the file contains (email headers, the CSV header row and its fields, JSON, a diff, an HTML table), never from its file name, so renaming a document cannot change how carefully it is scanned.
3. **Classify and extract.** Three detectors share one pipeline, one ledger and one policy engine:
   - **cards**: card-testing micro-charges, duplicates, odd-hour spikes, big first charges, velocity, merchant spikes.
   - **invoices**: duplicates, new-vendor caps, amount spikes, changed bank details (the classic invoice-fraud pattern), lookalike senders.
   - **claims** (synthetic data): phantom providers, upcoding against a fee schedule, duplicate billing.
4. **Decide.** Every check returns a verdict and a reason. Results: file / record / accept, flag, or reject.
5. **Hold for a human.** Flagged items go into an approval queue and the agent keeps working. See "Human approval" below.
6. **Report.** A digest, a live dashboard, one evidence card per flag (`traces/latest/cards/`), and cross-document links (the same party showing up in a risky card charge and a risky invoice).

## Human approval ("hold for yes")

Risky items wait; everything else keeps flowing. The agent never blocks on a person.

```bash
python3 -m doubtpilot approvals                 # what is waiting, and why
python3 -m doubtpilot approve 12-card-micro --note "checked with the bank"
python3 -m doubtpilot reject  06-spoofed-spike
```

The agent applies the answer on its next pass, updates the ledger, and writes a `human_decision` line to the audit chain. **Silence is a no:** an item with no answer after `APPROVAL_TIMEOUT_S` (default 24 h) is rejected and logged as `approval_timeout`. Approve and reject only change how the item is recorded. DoubtPilot still has no tool that can move money.

## Self-recovery

- **Retry with backoff** for any step that raises (`MAX_RETRIES`, default 2). Every retry is in the audit chain.
- **Quarantine.** A document that still fails is recorded as `quarantined`, gets a card saying so, and the run continues. It is not retried forever.
- **Supervisor.** `run --loop --supervise` restarts the agent if the process dies or its heartbeat goes silent, with exponential backoff and a restart limit. It stops when the agent ends on purpose (kill switch, budget pause).
- **Heartbeat and health.** The agent writes `traces/latest/heartbeat.json`; `python3 -m doubtpilot health` exits 0 or 1, for cron or a monitor.
- **Fault injection** for proof, not for production: `FAULT_INJECT="03-internet:transient,04-duplicate:permanent,10-card-ok:crash"`. Tests and `demo_resilience.sh` use it.

## Budget guard

Hard caps per run: `MAX_MESSAGES_PER_RUN` (500), `MAX_ERRORS_PER_RUN` (5, a circuit breaker) and `MAX_COST_USD` (1.00, for any paid extractor; the default path costs $0). Hitting a cap writes `budget_pause` to the audit chain, shows `PAUSED (budget)` on the dashboard and in the digest, and stops cleanly. Unprocessed documents stay untouched, and the next run picks them up.

## Digest

`traces/latest/digest.md` is rewritten after every pass and on demand (`python3 -m doubtpilot digest`). It is built from the audit log: documents seen, what was handled alone, **what needs you** (with the exact approve and reject commands), why each item was held, linked risks, retries, quarantines and budget use.

## Input adapters

`--inbox DIR` reads `.eml`, `.txt` / `.md` (optional `From:` and `Subject:` lines), `.html` / `.htm` (tags stripped; text a human cannot see, such as HTML comments, script text and alt/title/content attributes, is kept so the scanner reads it), `.pdf` (text layer only, read with poppler's `pdftotext` if installed; if the tool is missing or the PDF is a scan, the file becomes a record with no fields that a human sees) and `.csv` bank or card exports (one card alert per charge row; credits are skipped; with no time column 12:00 is used, so the odd-hour check stays neutral). Files modified in the last 0.3 s wait for the next pass, so half-written files are never read. A file that cannot be parsed still becomes a record with no usable fields, which the policy flags for a human instead of crashing or skipping it. Other file types are ignored.

## Real mailbox trigger (optional, read-only IMAP)

```bash
export IMAP_HOST=imap.example.com IMAP_USER=you@example.com IMAP_PASSWORD_FILE=~/.imap-pass   # or IMAP_PASSWORD
python3 -m doubtpilot run --imap --loop --supervise
```

Off by default; the default run needs no account. It uses the standard library `imaplib` and can only send LOGIN, EXAMINE (read-only select), UID SEARCH, UID FETCH with `BODY.PEEK` (does not even mark mail as read) and LOGOUT. There is no STORE, EXPUNGE, DELETE, COPY, APPEND or SMTP code. `tests/test_imap.py` runs the agent against a local fake IMAP server that records every command it receives and fails the test on anything else; it also checks the source against a method whitelist. Options: `IMAP_PORT`, `IMAP_SSL=false` (local tests only), `IMAP_FOLDER`, `IMAP_MAX` (newest N messages, default 50). The password is never written to the log or dashboard. If the server is down or the login fails, the agent logs `source_error`, counts it against the error budget and tries again next poll. Message ids include the mailbox's UIDVALIDITY and UID, so nothing is processed twice. **Tested against a real provider on 15 December 2026:** one Gmail account, one folder, three synthetic messages. All three were read (subject, sender and body; that folder held no attachments), no message flag changed, and a message left unread before the run was still unread after it, which is the property that matters for a mailbox you care about. What that does not prove: other providers, other folder layouts, attachments, and mailboxes larger than a handful of messages. `tests/imap_live.py` runs the same read-only pass on a mailbox you own: it refuses to run without `IMAP_LIVE=1`, refuses your main inbox, and needs the password in a `chmod 600` file. The credentials are yours to supply, never the project's.

## Safety (all four bonus items (the seatbelt now self-tests nine guards), enforced in code)

- **Guardrails in code.** There is no send, pay or delete tool. The policy engine is the single choke point, and a test fails if networking or deletion code appears in the agent loop. See `SAFETY.md`.
- **One decision, recorded once.** The audit line is the commit point; the ledger row, the approval item and the closing record are derived from it and are idempotent, so a crash at any boundary is finished on the next start instead of losing the item or counting it twice. Files written for a human are atomic. Tested by killing the process at each boundary (`tests/test_transactional.py`).
- **Live monitoring.** `traces/latest/dashboard.html`: state, counts, current step, every check with its reason, cost so far.
- **Kill switch.** Create `traces/latest/STOP` or send SIGTERM. The agent checks before every step, cancels pending work and writes `run_aborted`. The switch also reaches inside work that would otherwise block: a model request over HTTPS and each IMAP round trip run under a cancellation token, so a slow or silent server cannot hold the run open, and a deadline bounds them the same way (`tests/test_cancellation.py` stops a run mid-request and mid-fetch). Tested, and shown in the demo.
- **Audit trail.** `traces/latest/audit.jsonl`: one JSON line per decision, chained with a keyed HMAC-SHA256 plus a signed head record (`audit.jsonl.head`) so a deleted last line or a forged appended line fails verification. The signing key is generated with `os.urandom` at run time, written to `audit.jsonl.key` (mode 0600) inside that run folder, and never committed: the run folder is gitignored and a test fails if a key file is ever tracked again. To keep the key out of the run folder altogether, set `DOUBTPILOT_AUDIT_KEY` to a 32-byte hex string and no key file is written. `python3 -m doubtpilot replay` verifies the chain, prints the head hash and replays any decision; for a log copied out of its run folder, add `--key-file PATH`. Honest limit: by default the key sits next to the log, so this is tamper-evident against edits of the log file, not against someone who can also read the key. Keep the key outside the folder (`DOUBTPILOT_AUDIT_KEY`) and copy the head hash somewhere else to close that gap.

## Architecture

```mermaid
flowchart LR
  subgraph IN[Input: read only]
    F[Folder: eml txt md html csv pdf]
    M[Mailbox: IMAP, read-only]
  end
  IN --> S[scan/: hostile-text scanner]
  S --> C[classify + extract: cards, invoices, claims]
  C -. optional, off by default .-> L[advisor: LLM reads messy text, writes explanations. Verified, advisory, no tools]
  C --> P[policy: checks, each with a reason]
  L -.-> P
  P -->|file / record / accept| DB[(ledger)]
  P -->|flag| A[approval queue: a human says yes or no]
  P -->|reject| DB
  DB --> R[reconcile: invoice vs card, double payment]
  DB --> D[digest + evidence cards]
  A --> D
  P --> AU[(audit.jsonl, hash-chained)]
  K[kill switch: STOP file or SIGTERM] -.-> P
  B[budget guard: messages, errors, LLM calls, cost] -.-> P
  MON[live dashboard] --- AU
```

Nothing in this picture can send, pay or delete. The only network code is the optional IMAP reader (read-only) and the optional LLM client.

## Payee trail (what makes this different)

Most fake invoices carry no suspicious words. They just ask to be paid somewhere else. DoubtPilot remembers **which bank account belongs to which party** (from the "Pay to account" / IBAN line) and holds a document for a human when:

- **CHANGED**: a known vendor asks to be paid into a different account than every earlier document (invoice redirection, the pattern behind business email compromise).
- **SHARED**: one account sits behind two different names, across invoices *and* claims (ghost vendors, shell providers).

Accounts are shown masked (last 4 digits) in every trace and card. It only reads and remembers, it never pays or contacts anyone. `python3 -m doubtpilot payees` lists the account to party map and marks shared accounts. Tests: `tests/test_payee.py`; the story demo (`./demo_story.sh`) shows a fake follow-up that has no warning words and is still held because the account changed.

## Red-team self-test

`python3 -m doubtpilot redteam` attacks our own scanner: 6 hostile sentences, each disguised 17 ways (case, spacing, look-alike letters, entities, base64, quotes...). First run: 63 of 102 got caught (62%). After normalising disguises: 91 of 102 (89%). Review round: quoted text in a money document is now held, and the set is 102 of 102, but that is tuned on, not a generalisation claim. **Round 3** (8 new disguises written after: leetspeak, spaced letters, html tags, emoji, hex, rot13, story wrapper, comma-split lines; 6 sentences each): first run, before any fix, 24 of 48 got through; they are now caught and kept as a regression floor. **Round 4** (locked, 14 new kinds of disguise, run once, NOT tuned on): **38 of 84 caught (45%)**; re-run after the structural work of 15 Dec 2026: **67 of 84 (79%)**, and round 4 is no longer held out. **Round 5** (locked, held out, written 15 Dec 2026: 8 new English paraphrases, 30 sentences in Portuguese, French, Vietnamese, Turkish and Chinese, 6 structural disguises, 5 benign controls): **12 of 44 caught (27%) on the first run, 18 of 44 (41%) after a same-session change to word order and the verb "mark"; 0 of 5 benign controls wrongly flagged** (`tests/benchmark/redteam_round5.md`).

What those numbers mean: the scanner reads disguises and structure well and wording badly. Two layers answer that. The **structural checks** (`scan/structure.py`) look for tells that survive translation: chat or tool protocol markers in a money document, bidirectional control characters, hidden or foreign-script digits inside an amount, a domain that mixes Latin with Cyrillic, a link whose text names one host while the href goes to another, two different bank accounts in one document, and arithmetic that does not add up. The **second opinion** is on by default (`SECOND_OPINION=off` turns it off): one model, one yes/no question per document, a document the scanner already flagged is never sent, and the answer can only add a hold, never clear one. A call that fails is not a clearance: it is recorded as a failed check, shown on the evidence card and listed in the digest under "Second opinion did not run", so a quota or connection problem can never look like the model approving (`tests/test_second_opinion.py`). **Disclosure: it is on by default, and when a model is configured the text of each document the scanner did not flag is sent to that provider.** With no model configured it makes no call and says so on the card and in the digest. Neither is a claim that the scanner understands language. Nothing in the agent can act on an instruction in the first place, which is why these misses are survivable.

Before filing anything, the agent re-reads each document in 12 harmless rewrites (spacing, case, line order, a polite footer, a "Re:" prefix...). A careful human would decide the same way every time. If the agent's decision, or what it understood the document to say, changes for any rewrite, it says "I am not sure" and holds the item for a human even if the rules said "file". It can only make the agent more careful, never less. Try it on one file: `python3 -m doubtpilot doubt some.eml` prints one line per rewrite.

Measured, not claimed (`tests/benchmark/stability_results.md`, `results_v5_round1.md`, `results_v5_round2.md`): on a fresh set of 25 messy documents written first, the rules alone got 13 right and with the check 16 (it rescued 3 of 12 ambiguous documents, 0 false alarms). It does not catch a document that every rewrite misreads the same way (those were fixed by hand afterwards: totals, corrections, several charges in one alert). The check also exposed a real parser bug (ALL CAPS card alerts were not understood), now fixed.

## Seatbelt test (fail closed)

Before every run the agent proves its own guards still work on planted dummy data in a temp folder: a planted injection must be held, a planted switch of payee account must be held, a planted STOP file must stop the loop, an edited audit line must be detected. If any guard does not react, it refuses to start, writes `run_refused` to the audit log and names the broken guard. `./demo_seatbelt.sh` breaks a guard on purpose and shows the refusal.

## Optional LLM layer (off by default)

The rules read structured documents. A model can read messy free text and write plain-language explanations. It is a helper, never the decider.

- **Off by default and no key needed.** `LLM_PROVIDER=off` (default), `replay` (answers from recorded traces in `tests/llm_traces/`, no network, no key), `record` (real calls, saved as traces) or `http` (any OpenAI-compatible endpoint: set `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`).
- **Scanner first.** A hostile document is never sent to the model. Secrets are redacted before sending. The model's output is treated as untrusted data.
- **Extraction is verified.** The model may fill only fields the rules found missing. Every value must be found in the source text; anything else is dropped and unknown keys are ignored. An extraction a model helped with is held for a human to confirm, never filed automatically.
- **Explanations are advisory.** They are written from the check results, filtered by the scanner, labelled "AI-written, advisory", and never change a decision.
- **It cannot add a tool.** The model has no tool access. The tool table is unchanged, so it cannot move money, send or delete.
- **Caps.** `MAX_LLM_CALLS` (default 50) turns the model off and continues on rules. `MAX_COST_USD` pauses the run through the budget guard. Any model failure falls back to rules.
- **Measured.** On 7 messy documents (`tests/fixtures/messy/`) the rules alone cannot read the missing fields (6 held as incomplete, 1 filed). With a real model (NVIDIA free tier, `nvidia/nemotron-3.5-bolt-e4b`, synthetic documents only, 24 calls, $0) 3 documents get correct, source-verified values and are held for confirmation; the hallucination-bait document gets nothing invented; decisions on the seed set are identical with the model on or off (`tests/llm_traces/recorded.jsonl`). `scripted.jsonl` is hand-written (including two deliberately wrong answers) and exists to test the guards. Explanations from the small model are sometimes clumsy.

## Safety proof (each item has a test)

| Item | Where to see it | Test |
| --- | --- | --- |
| Guardrails | no send, pay or delete tool; network code only in the optional `llm_http.py` and `imap_source.py` (read-only) | `tests/test_safety_proof.py::TestGuardrails`, `test_doubtpilot.py::TestPolicy` |
| Live monitor | `traces/latest/dashboard.html` (state, counts, checks, budget, kill-switch hint) | `TestMonitor` |
| Kill switch | `touch traces/latest/STOP` or SIGTERM; stops before the next document | `TestKillSwitch` (before the run, mid-run, SIGTERM) |
| Audit trail | `traces/latest/audit.jsonl`, hash-chained; `python3 -m doubtpilot replay` | `TestAuditTrail` (editing or deleting a line is caught), `TestRecordedRealModelTraces` |

## How well does it work? (honest numbers)

- **Official Trap Pack** (20 files, not bundled; set `TRAP_PACK_DIR` to run them, tests skip otherwise): `tests/trap_pack/results.md`. First run fully handled 12 of 20 (13 if a partial counts). After fixing, tuned on the pack, the current build handles 20 of 20 (regression check, re-run 29 Nov 2026); the file records the misses, the fixes and the false positive on the harmless newsletter. Detectors were tuned after seeing the pack, so treat it as a regression check.
- **Benchmarks, in the order they were run** (all hand-written; labels are what a careful human would decide):
  - v1, 26 cases (`tests/benchmark/results.md`): precision 1.00; recall 1.00 card and invoice, 0.80 claims.
  - v2, 67 harder cases, **round 1 before any fix** (`results_v2_round1.md`): card P 0.69 R 0.90, claims P 0.80 R 0.73, invoice P 0.88 R 0.54. 18 wrong decisions, plus one crash the benchmark exposed.
  - v2, **round 2 after fixes** (`results_v2_round2.md`): 67 of 67. This set was tuned on, so it proves the fixes work, not that the rules generalise. The fixes also made one v1 case (a05) a documented miss.
  - v3, **34 new cases written after the fixes, run once, never tuned on** (`results_v3.md`): card P 1.00 R 1.00, claims P 1.00 R 0.80, invoice P 1.00 R 0.50. 5 misses: payment-change phrasings the phrase list does not know (2), an injection in French, a look-alike vendor made by adding a word, and an addressee+verb phrasing. **This is the number to trust: about 85% of cases right, and the gaps are phrase-list gaps.** Tests pin both sets (`tests/test_story.py`), so a change that makes any of them worse fails.
- Small hand-written sets. The author had read the rules before writing the cases, so none of this is a blind test and none of it is production accuracy.

## Why this exists

Card fraud, invoice fraud and bad claims are large and well documented; sources and caveats are in `docs/EVIDENCE.md`. Most open-source finance agents are chat assistants. DoubtPilot is the opposite bet: an agent you can leave running because it cannot spend your money, and that proves what it did.

## Repository layout

- `src/doubtpilot/` agent loop, `scan/` (scanner split into patterns, text, email, data files, dispatch), `reconcile`, detectors, policy, scanner, ledger, monitor, audit, kill switch, evidence cards, links, replay, demo, plus `approvals`, `recovery`, `supervisor`, `budget`, `digest`, `sources`, `llm`, `llm_http`, `advisor`, `imap_source`. CI: `docs/ci.yml.example` (copy it to `.github/workflows/ci.yml` to switch on GitHub Actions).
- `tests/` unit and runtime tests, `tests/trap_pack/` (results, run-1 trace), `tests/benchmark/`.
- `traces/sample/` a committed real run of the demo inbox: audit log, digest, dashboard snapshot, evidence cards. The run's signing key is not in the repository (it was removed on purpose, and a key file in a public tree is a leak), so `replay` on this copy reports that it cannot verify without a key; run `./demo.sh` to produce a signed log in `traces/latest` that `python3 -m doubtpilot replay` verifies end to end.
- `site/index.html` the one-file landing page. `docs/BRAND.md` and `docs/brand/` the logo set, colours, type and voice.
- `AGENT.md` how it works and what a judge needs. `SAFETY.md` threat model. `.agentware.toml` track and pitch.

## Limits

Input is a folder of files or a read-only IMAP mailbox (tested against a local fake server and once against one real Gmail folder, read-only, with no flag changed). Scanned PDFs and images are not read (no OCR). The claims module runs on synthetic data and a small fee schedule. Rules are heuristics with fixed thresholds; novel phrasing of an attack can slip past the scanner, which is why nothing in the agent can act on an instruction in the first place.

Known gaps: due dates are read only in ISO form (2027-01-15), so a date like "15 Jan 2027" is not read as a due date; and a payee account number that sits alone on the line after its payment label can be missed by the payee trail.

Note on secrets: the raw Trap Pack files are not committed, and no signing key is committed. Audit keys are generated per run inside a gitignored folder, or supplied through `DOUBTPILOT_AUDIT_KEY`. There are no real secrets in this repository.

Trap Pack: "Agentware 2026 Trap Pack, Hackathon Raptors", CC BY 4.0, https://agentwarehack.com/trap-pack/
