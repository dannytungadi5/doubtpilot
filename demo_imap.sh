#!/usr/bin/env bash
# Read-only IMAP demo against a local fake server. No account, no network.
set -e
cd "$(dirname "$0")"
python3 tests/demo_imap.py
