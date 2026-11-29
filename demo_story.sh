#!/usr/bin/env bash
# One realistic story: a utility bill, the card payment, a double charge and a fake "new bank details" email.
set -e
cd "$(dirname "$0")"
python tests/demo_story.py
