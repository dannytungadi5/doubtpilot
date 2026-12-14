"""The unattended loop: trigger -> see -> classify -> decide -> act -> report."""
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
        led.add(det.NAME, fields, status)
        mon.step("ledger_write", f"{det.NAME} {fields['ref']} -> {status}")
        if action == "flag" and appr is not None:
            why = "; ".join(trapscan.redact(c["reason"]) for c in checks if c["verdict"] == "fail") or "flagged"
            appr.request(safe_id(msg.id), det.NAME, fields["ref"], why,
                         f"{det.NAME} {fields.get('party')} {fields.get('amount')} (message {msg.id})")
    else:
        mon.step("rejected", checks[-1]["reason"])
    aud.log("action", message=msg.id, detector=det.NAME, action=action)
    return action

def report(led, mon, aud, counts, run_dir, bud=None, state=None, appr=None):
    s = led.summary()
    linked = links.find(led)
    mon.pending = len(appr.pending()) if appr else 0
    mon.budget = bud.snapshot() if bud else {}
    digest.write(run_dir, bud.snapshot() if bud else None, state or mon.state)
    mon.render()
    return s, linked

def apply_decisions(appr, led, mon, aud, cfg):
    for item, verdict, note, source in appr.collect(cfg.approval_timeout):
        status = "approved" if verdict == "approve" else "rejected"
        led.set_status(item["kind"], item["ref"], status)
        aud.log("human_decision" if source == "human" else "approval_timeout",
                id=item["id"], verdict=verdict, source=source, note=trapscan.redact(note))
        mon.step("decision", f"{item['id']}: {verdict} ({source})")

def quarantine(msg, err, led, mon, aud):
    reason = trapscan.redact(f"{type(err).__name__}: {err}")[:200]
    aud.log("quarantined", message=msg.id, error=reason)
    led.add("error", {"ref": f"error:{msg.id}", "party": trapscan.redact(msg.sender)[:80], "subject": msg.subject[:80],
                      "amount": None, "currency": None, "doc_date": None, "meta": {"error": reason}}, "quarantined")
    d = Path(mon.run_dir) / "cards"; d.mkdir(parents=True, exist_ok=True)
    (d / f"{safe_id(msg.id)}.md").write_text(
        f"# QUARANTINED: {msg.id}\n\n- Error after retries: {reason}\n- The document was not filed. "
        "Nothing else was affected; the run continued.\n\n## Suggested human step\n\n"
        "Open the source file and check it by hand.\n")
    mon.step("quarantined", f"{msg.id}: {reason}")

def run(cfg, once=True, run_dir="traces/latest") -> dict:
    mon, aud = monitor.Monitor(run_dir), audit.AuditLog(f"{run_dir}/audit.jsonl")
    cancel = killswitch.Cancel(run_dir)      # the kill switch, in a form blocking calls can watch
    led, appr, hb = ledger.Ledger(), approvals.Approvals(run_dir), recovery.Heartbeat(run_dir)
    bud = budget_mod.Budget(cfg.max_messages, cfg.max_errors, cfg.max_cost, cfg.max_llm_calls)
    adv = None
    if cfg.llm_provider != "off" or cfg.llm_override is not None:
        try:
            adv = advisor_mod.Advisor(cfg, cfg.llm_override or llm.make_provider(cfg), bud, aud, mon, cancel=cancel)
        except llm.LLMError as e:
            aud.log("llm_disabled", reason=str(e)); mon.step("llm_disabled", f"{e}; running with rules only")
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
    counts, announced = {}, set()
    try:   # what earlier runs already announced stays announced (no repeats after a restart)
        for line in open(f"{run_dir}/audit.jsonl"):
            e = json.loads(line); d = e["data"]
            if e["event"] == "linked_risk":
                announced.add((d["a"], d["b"]))
            elif e["event"] in ("reconciled", "double_payment"):
                announced.add((e["event"], d["invoice"], tuple(d["charges"])))
    except (OSError, ValueError, KeyError):
        pass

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
            apply_decisions(appr, led, mon, aud, cfg)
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
