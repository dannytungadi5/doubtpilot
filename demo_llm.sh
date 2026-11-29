#!/usr/bin/env bash
# Messy documents, rules only vs. with a model. No key, no network: the model answers come from recorded traces.
set -e
cd "$(dirname "$0")"
REPO=$PWD
export PYTHONPATH="$REPO/src"
for mode in off replay; do
  W=$(mktemp -d); cp -r tests/fixtures/messy "$W/inbox"
  echo "=== LLM_PROVIDER=$mode ==="
  (cd "$W" && LLM_PROVIDER=$mode LLM_TRACE_DIR="$REPO/tests/llm_traces" python3 -m doubtpilot run --mock --inbox inbox >/dev/null \
    && python3 - <<'PY'
import json
n=0
for l in open("traces/latest/audit.jsonl"):
    e=json.loads(l)
    if e["event"] in ("llm_extraction","llm_skipped","llm_rejected"):
        print(" ", e["event"], {k:str(v)[:70] for k,v in e["data"].items()})
        n+=1
print("  model events:", n)
PY
  python3 -m doubtpilot digest | head -12) || true
  rm -rf "$W"
done
