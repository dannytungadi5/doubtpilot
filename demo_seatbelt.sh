#!/usr/bin/env bash
# Seatbelt: the agent tests its own guards before every run; break one on purpose and it refuses to start.
set -e
cd "$(dirname "$0")"
python3 tests/demo_seatbelt.py
