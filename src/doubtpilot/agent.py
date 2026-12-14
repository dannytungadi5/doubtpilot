"""The unattended loop: trigger -> see -> classify -> decide -> act -> report.

The action step is transactional in the way a set of files can be: one fsync'd audit line (`decided`) is the commit
point, and everything that follows - the ledger row, the approval item, the closing `action` line - is derived from it
and is idempotent. A crash at any boundary is finished by `recover()` on the next start instead of being lost or
counted twice."""
import json, re, time
from pathlib import Path
from . import advisor as advisor_mod, approvals, reconcile, audit, budget as budget_mod, cards_out, digest, killswitch, ledger, links, monitor, payee, selftest, stability, llm, recovery, sources, trapscan
from .detectors import classify

OK_ACTIONS = {"file": "filed", "record": "recorded", "accept": "accepted"}

def safe_id(s):
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)

def process_message(msg, led, mon, aud, cfg, appr=None, adv=None) -> str:
    killswitch.check(mon.run_dir)
    det = classify(msg)
    txn = f"{det.NAME}:{msg.id}"
    if led.has_txn(txn):
        # Already recorded by an earlier pass whose crash happened before the message was marked seen. Repeating the
        # write would double the history a detector compares against, so the decision is reused as it stands.
        aud.log("duplicate_skipped", message=msg.id, detector=det.NAME, txn=txn,
                reason="this document is already recorded; a restart must not count it twice")
        mon.step("duplicate_skipped", f"{msg.id} was already recorded; nothing written again")
        return "duplicate"
    mon.step("classify", f"{msg.id} -> {det.NAME} detector (from {msg.sender})")
    fields = det.extract(msg)
    fields["scan"] = trapscan.scan_money(msg.subject + "\n" + msg.body)
    fields["raw_body"] = msg.body
    fields["attachments"] = msg.attachments
    if adv is not None:
        adv.extract(msg, det.NAME, fields)
    aud.log("extracted", message=msg.id, detector=det.NAME,
            fields={k: v for k, v in fields.items() if k not in ("raw_body", "scan")},
            scan=[f["kind"] for f in fields["scan"]])
    if det.NAME in ("invoice", "claim"):
        acct = payee.extract(msg.body)
        if acct:
            fields["meta"]["payee"] = acct
    mon.step("extract", f"{det.NAME}: party={fields['party']} amount={fields['amount']} ref={fields['ref']}")

    killswitch.check(mon.run_dir)
    history = led.history(det.NAME)
    action, checks = det.evaluate(fields, history, cfg)
    # The second opinion is asked as soon as the rules would let the document through, before the checks below can hold
    # it: that way a call that fails is still recorded on the card of a document that ends up held for another reason.
    if adv is not None and action in OK_ACTIONS:
        verdict, why = adv.second_opinion(msg, det.NAME, fields)   # advisory: it can add a hold, never clear one
        if verdict == "held":
            checks.append({"check": "second_opinion", "verdict": "fail", "reason": why})
            action = "flag"
        elif verdict == "failed":
            # The rules still decide, but a call that did not happen is not a clearance: it is recorded as a failed
            # check, shown on the card and listed in the digest under its own heading.
            checks.append({"check": "second_opinion_unavailable", "verdict": "fail",
                           "reason": f"the second opinion did not run: {why}. This document was decided by the rules "
                                     "alone, and no model cleared it"})
            mon.step("second_opinion_unavailable", f"{msg.id}: {why}")
    if fields["meta"].get("llm_assisted") and action in OK_ACTIONS and not cfg.llm_trust_verified:
        checks.append({"check": "llm_extraction", "verdict": "fail",
                       "reason": f"fields {', '.join(fields['meta']['llm_assisted'])} were read by an AI model from free text; "
                                 "each value was found in the source, but a human should confirm before it is trusted"})
        action = "flag"
    if det.NAME in ("invoice", "claim"):
        pchecks = payee.check(led, fields, det.NAME)
        checks.extend(pchecks)
        if action in OK_ACTIONS and any(c["verdict"] == "fail" for c in pchecks):
            action = "flag"
    if cfg.stability and action in OK_ACTIONS:
        unsure, flips, total, which = stability.doubt(msg, led, cfg)
        if unsure:
            checks.append({"check": "stability", "verdict": "fail",
                           "reason": f"I am not sure: my decision changed in {flips} of {total} harmless rewrites of this document ({', '.join(which[:3])}"
                                     f"{'...' if len(which) > 3 else ''}). An answer that depends on formatting should be checked by a human"})
            action = "flag"
        else:
            checks.append({"check": "stability", "verdict": "pass", "reason": f"same decision in all {total} harmless rewrites"})
    aud.log("policy", message=msg.id, detector=det.NAME, action=action, checks=checks)
    for c in checks:
        mon.step(f"{det.NAME}:{c['check']}", f"{c['verdict']} - {c['reason']}")

    killswitch.check(mon.run_dir)
    if action in ("flag", "reject"):
        note = adv.explain(msg, det.NAME, fields, checks, action) if adv is not None else None
        cards_out.write(mon.run_dir, msg, det.NAME, fields, checks, history, action, note)
    if action in OK_ACTIONS or action == "flag":
        status = OK_ACTIONS.get(action, "flagged")
        fields.pop("raw_body", None); fields.pop("attachments", None); fields.pop("scan", None)
        if fields["ref"] is None:
            fields["ref"] = f"unparsed:{msg.id}"
        approval = None
        if action == "flag" and appr is not None:
            why = "; ".join(trapscan.redact(c["reason"]) for c in checks if c["verdict"] == "fail") or "flagged"
            approval = {"id": safe_id(msg.id), "kind": det.NAME, "ref": fields["ref"], "reason": why,
                        "summary": f"{det.NAME} {fields.get('party')} {fields.get('amount')} (message {msg.id})"}
        # The commit point: one line, fsynced and hash-chained. It deliberately does not carry the extracted fields:
        # a bank account number belongs in the ledger, not in a trace, and accounts stay masked everywhere else.
        record = {"txn": txn, "message": msg.id, "detector": det.NAME, "action": action, "status": status,
                  "approval": approval}
        aud.log("decided", **record)
        apply_decision(record, led, mon, aud, appr, fields=fields)
    else:
        mon.step("rejected", checks[-1]["reason"] if checks else "rejected")
        aud.log("action", message=msg.id, detector=det.NAME, action=action, txn=txn)
    return action

def apply_decision(rec, led, mon, aud, appr=None, fields=None):
    """Apply one recorded decision. Safe to run again: the ledger insert is keyed by the transaction id and the
    approval item is only created when it does not exist yet.

    `fields` is passed in the run that decided, because the commit record keeps the account number out of the audit
    log. During recovery the fields are not available; if the ledger row is missing then, the decision is left for the
    next pass, which reprocesses the untouched document instead of guessing at it."""
    txn = rec["txn"]
    if fields is not None:
        if led.add(rec["detector"], fields, rec["status"], txn=txn):
            mon.step("ledger_write", f"{rec['detector']} {fields['ref']} -> {rec['status']}")
    elif not led.has_txn(txn):
        aud.log("recovery_deferred", txn=txn, message=rec["message"],
                reason="the ledger row was never written; the document is still in the inbox and will be processed again")
        mon.step("recovery_deferred", f"{rec['message']}: will be processed again from the source document")
        return False
    ap = rec.get("approval")
    if ap and appr is not None:
        if appr.request(ap["id"], ap["kind"], ap["ref"], ap["reason"], ap["summary"]):
            mon.step("queued_for_human", f"{ap['id']} is waiting for you")
    aud.log("action", message=rec["message"], detector=rec["detector"], action=rec["action"], txn=txn)

def recover(run_dir, led, mon, aud, appr=None):
    """Finish decisions a crash left half-applied: recorded in the audit log, not yet in the ledger or the queue."""
    decided, applied = {}, set()
    for e in audit.read_entries(f"{run_dir}/audit.jsonl"):
        d = e.get("data") or {}
        if e.get("event") == "decided" and d.get("txn"):
            decided[d["txn"]] = d
        elif e.get("event") == "action" and d.get("txn"):
            applied.add(d["txn"])
    done = []
    for txn, rec in decided.items():
        if txn in applied:
            continue
        aud.log("recovered", txn=txn, message=rec["message"],
                reason="the run stopped between recording this decision and applying it")
        apply_decision(rec, led, mon, aud, appr)
        mon.step("recovered", f"{txn}: finished a decision interrupted by a crash")
        done.append(txn)
    return done

def report(led, mon, aud, counts, run_dir, bud=None, state=None, appr=None):
    s = led.summary()
    linked = links.find(led)
    mon.pending = len(appr.pending()) if appr else 0
    mon.budget = bud.snapshot() if bud else {}
    digest.write(run_dir, bud.snapshot() if bud else None, state or mon.state)
    mon.render()
    return s, linked

def apply_decisions(appr, led, mon, aud, cfg, decided_ids=None):
    """Apply human answers: record the decision, change the ledger, and only then retire the item."""
    seen = decided_ids if decided_ids is not None else set()
    for item, verdict, note, source in appr.ready(cfg.approval_timeout):
        status = "approved" if verdict == "approve" else "rejected"
        led.set_status(item["kind"], item["ref"], status)
        if item["id"] not in seen:
            aud.log("human_decision" if source == "human" else "approval_timeout",
                    id=item["id"], verdict=verdict, source=source, note=trapscan.redact(note))
            seen.add(item["id"])
        mon.step("decision", f"{item['id']}: {verdict} ({source})")
        appr.archive(item["id"])

def quarantine(msg, err, led, mon, aud):
    reason = trapscan.redact(f"{type(err).__name__}: {err}")[:200]
    aud.log("quarantined", message=msg.id, error=reason)
    led.add("error", {"ref": f"error:{msg.id}", "party": trapscan.redact(msg.sender)[:80], "subject": msg.subject[:80],
                      "amount": None, "currency": None, "doc_date": None, "meta": {"error": reason}}, "quarantined",
            txn=f"error:{msg.id}")
    d = Path(mon.run_dir) / "cards"; d.mkdir(parents=True, exist_ok=True)
    cards_out.write_quarantine(mon.run_dir, msg, reason)
    mon.step("quarantined", f"{msg.id}: {reason}")

def run(cfg, once=True, run_dir="traces/latest") -> dict:
    mon, aud = monitor.Monitor(run_dir), audit.AuditLog(f"{run_dir}/audit.jsonl")
    cancel = killswitch.Cancel(run_dir)      # the kill switch, in a form blocking calls can watch
    led, appr, hb = ledger.Ledger(), approvals.Approvals(run_dir), recovery.Heartbeat(run_dir)
    bud = budget_mod.Budget(cfg.max_messages, cfg.max_errors, cfg.max_cost, cfg.max_llm_calls)
    adv, provider, opinion, opinion_error = None, None, None, ""
    try:
        if cfg.llm_override is not None:
            provider = cfg.llm_override
        elif cfg.llm_provider != "off":
            provider = llm.make_provider(cfg)
    except llm.LLMError as e:
        aud.log("llm_disabled", reason=str(e)); mon.step("llm_disabled", f"{e}; extraction and explanations are off")
    if getattr(cfg, "second_opinion", True):
        opinion = provider
        if opinion is None:
            try:
                opinion = llm.http_provider(cfg)      # a key is enough: the opinion does not need the full LLM layer
            except llm.LLMError as e:
                opinion_error = f"no model is configured ({e})"
                aud.log("second_opinion_unavailable", reason=opinion_error)
                mon.step("second_opinion_unavailable", opinion_error)
    if provider is not None or cfg.llm_provider != "off" or opinion is not None or opinion_error:
        adv = advisor_mod.Advisor(cfg, provider, bud, aud, mon, cancel=cancel, opinion=opinion,
                                  opinion_error=opinion_error)
    faults = recovery.Faults(cfg.fault_inject, run_dir)
    if cfg.seatbelt:
        results = selftest.run()
        bad = selftest.failures(results)
        aud.log("seatbelt", results=[{"guard": c.name, "ok": c.ok, "detail": c.detail} for c in results])
        for c in results:
            mon.step(f"seatbelt:{c.name}", ("ok - " if c.ok else "BROKEN - ") + c.detail)
        if bad:
            names = ", ".join(c.name for c in bad)
            aud.log("run_refused", broken=[c.name for c in bad])
            mon.step("run_refused", f"my own safety test failed ({names}); I will not process anything until it is fixed")
            hb.beat("REFUSED (seatbelt)")
            return {"refused": True, "broken": [c.name for c in bad]}
    aud.log("run_start", source=cfg.mailbox_source, extractor=cfg.extractor, dry_run=cfg.dry_run,
            llm=cfg.llm_provider if adv and cfg.llm_override is None else ("injected" if adv else "off"),
            caps=bud.snapshot())
    mon.step("run_start", f"source={cfg.mailbox_source} extractor={cfg.extractor}")
    counts, announced, decided_ids = {}, set(), set()
    try:   # what earlier runs already announced stays announced (no repeats after a restart)
        for e in audit.read_entries(f"{run_dir}/audit.jsonl"):
            d = e.get("data") or {}
            if e["event"] == "linked_risk":
                announced.add((d["a"], d["b"]))
            elif e["event"] in ("reconciled", "double_payment"):
                announced.add((e["event"], d["invoice"], tuple(d["charges"])))
            elif e["event"] in ("human_decision", "approval_timeout") and d.get("id"):
                decided_ids.add(d["id"])
    except (OSError, ValueError, KeyError):
        pass
    try:   # finish anything a crash left half-applied before reading new work
        recover(run_dir, led, mon, aud, appr)
    except killswitch.Stopped:
        raise

    def handle(msg):
        def attempt(n):
            faults.hit(msg.id, n)
            return process_message(msg, led, mon, aud, cfg, appr, adv)
        def on_retry(n, e):
            aud.log("retry", message=msg.id, attempt=n, error=trapscan.redact(str(e))[:120])
            mon.step("retry", f"{msg.id}: attempt {n} failed ({e}); trying again")
        try:
            return recovery.with_retries(attempt, cfg.max_retries, cfg.retry_backoff, on_retry)
        except (killswitch.Stopped, budget_mod.BudgetExceeded):
            raise
        except Exception as e:  # noqa: BLE001
            quarantine(msg, e, led, mon, aud)
            led.mark_seen(msg.id)
            bud.error()
            return "quarantine"

    try:
        while True:
            killswitch.check(run_dir)
            hb.beat("RUNNING")
            apply_decisions(appr, led, mon, aud, cfg, decided_ids)
            try:
                messages = sources.read(cfg, settle=0.0 if once else cfg.settle, cancel=cancel)
            except killswitch.Stopped:
                raise
            except Exception as e:  # noqa: BLE001 - a flaky mailbox must not kill the agent
                aud.log("source_error", error=trapscan.redact(str(e))[:160])
                mon.step("source_error", f"could not read the mailbox: {trapscan.redact(str(e))[:100]}; will try again")
                bud.error()
                messages = []
            new = [m for m in messages if not led.is_seen(m.id)]
            if new or once:
                mon.step("read_mailbox", f"{len(messages)} total, {len(new)} new")
            for msg in new:
                bud.before_message()
                a = handle(msg)
                counts[a] = counts.get(a, 0) + 1
                led.mark_seen(msg.id)
                bud.message_done()
                hb.beat("RUNNING")
            s, linked = report(led, mon, aud, counts, run_dir, bud, appr=appr) if (new or once) else (None, [])
            for l in linked:
                key = (l["a"], l["b"])
                if key not in announced:
                    announced.add(key)
                    aud.log("linked_risk", **l)
                    mon.step("linked_risk", l["why"])
            matches, doubles = reconcile.find(led)
            for kind, items in (("reconciled", matches), ("double_payment", doubles)):
                for r in items:
                    key = (kind, r["invoice"], tuple(r["charges"]))
                    if key not in announced:
                        announced.add(key)
                        aud.log(kind, **r)
                        mon.step(kind, r["why"])
            if once:
                break
            time.sleep(cfg.poll_interval)
    except killswitch.Stopped as e:
        aud.log("run_aborted", reason=str(e))
        mon.step("run_aborted", str(e))
        report(led, mon, aud, counts, run_dir, bud, appr=appr)
        hb.beat("STOPPED (kill switch)")
        return {"aborted": True, **counts}
    except budget_mod.BudgetExceeded as e:
        aud.log("budget_pause", reason=str(e), **bud.snapshot())
        mon.step("budget_pause", f"{e}. Paused; remaining documents are untouched.")
        report(led, mon, aud, counts, run_dir, bud, state="PAUSED (budget)", appr=appr)
        hb.beat("PAUSED (budget)")
        return {"paused": True, "reason": str(e), **counts}
    mon.step("run_end", f"{counts}")
    s, _ = report(led, mon, aud, counts, run_dir, bud, appr=appr)
    aud.log("run_end", counts=counts, ledger=s)
    hb.beat("DONE")
    return {"aborted": False, **counts}
