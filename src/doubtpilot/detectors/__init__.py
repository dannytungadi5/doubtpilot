"""Detector registry + document classification. One pipeline, three detectors."""
from . import cards, claims, invoices

DETECTORS = [cards, claims, invoices]

def classify(msg):
    text = f"{msg.sender} {msg.subject}".lower()
    for d in DETECTORS:
        if any(k in text for k in d.KEYWORDS):
            return d
    return invoices  # default: most money documents are invoices; policy flags oddities
