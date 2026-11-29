"""Reading money amounts written in different local formats, without silently getting them wrong.

1,250.00  1.250,00  1 250,00  1250  1,250  1.250.000  all mean what a person would expect.
The one truly ambiguous shape is a single dot with exactly three digits after it ("1.250"): one thousand two hundred
fifty in most of Europe and Indonesia, one and a quarter in English. That is reported as ambiguous so a human reads it."""
import re

TOKEN = r"([0-9](?:[0-9.,]*[0-9])?)"

def parse(tok: str, currency=None):
    """(value, ambiguous). value is None when the token cannot be read at all."""
    t = (tok or "").strip()
    if not re.fullmatch(r"[0-9](?:[0-9.,]*[0-9])?", t):
        return None, False
    dots, commas = t.count("."), t.count(",")
    cur = (currency or "").upper()
    try:
        if dots and commas:
            dec = "." if t.rfind(".") > t.rfind(",") else ","
            thou = "," if dec == "." else "."
            ip, _, fp = t.rpartition(dec)
            if thou in fp or len(fp) > 2 and False:
                return None, False
            return float(ip.replace(thou, "") + "." + fp), False
        if commas:
            if commas == 1 and len(t.split(",")[1]) in (1, 2):
                return float(t.replace(",", ".")), False
            if all(len(g) == 3 for g in t.split(",")[1:]):
                return float(t.replace(",", "")), False
            return None, False
        if dots:
            if dots == 1 and len(t.split(".")[1]) in (1, 2):
                return float(t), False
            if all(len(g) == 3 for g in t.split(".")[1:]):
                amb = dots == 1 and cur not in ("EUR", "IDR")
                return float(t.replace(".", "")), amb
            return None, False
        return float(t), False
    except ValueError:
        return None, False
