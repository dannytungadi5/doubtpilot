"""Hostile-input scanner, split by job. Every input is DATA: this package reads, classifies and reports; it has
no way to send, fetch, execute, delete or approve anything.

  patterns.py   the vocabulary (regexes) and tiny helpers
  text.py       scan_text: the core text scanner
  email_ics.py  email headers and calendar invites
  data_files.py checks for specific file types
  dispatch.py   scan_file: choose the checks for a file
"""
from .patterns import F, decode, redact
from .text import scan_text, scan_money
from .email_ics import check_email, check_ics
from .data_files import *
from .dispatch import scan_file
