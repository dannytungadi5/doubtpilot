#!/usr/bin/env bash
# One command, no keyboard needed: documents arrive over time, the kill switch fires mid-run, the agent resumes.
set -e
cd "$(dirname "$0")"
export PYTHONPATH=src
python3 -m doubtpilot demo
