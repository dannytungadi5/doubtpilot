#!/usr/bin/env bash
# Crash, flaky step, poisoned file, human approval, budget pause. About 40 seconds, no keyboard.
set -e
cd "$(dirname "$0")"
export PYTHONPATH=src
python -m doubtpilot demo-resilience
