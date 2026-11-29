"""Mailbox sources. Mock mode reads .eml files from a local directory."""
from dataclasses import dataclass
from email import policy as em_policy
from email.parser import BytesParser
from pathlib import Path

@dataclass
class Message:
    id: str
    sender: str
    subject: str
    body: str
    attachments: list

def read_mock(maildir: str) -> list:
    out = []
    for p in sorted(Path(maildir).glob("*.eml")):
        msg = BytesParser(policy=em_policy.default).parsebytes(p.read_bytes())
        body = ""
        atts = []
        if msg.is_multipart():
            for part in msg.walk():
                disp = part.get_content_disposition()
                if disp == "attachment":
                    atts.append(part.get_filename() or "unnamed")
                elif part.get_content_type() == "text/plain" and not body:
                    body = part.get_content()
        else:
            body = msg.get_content()
        out.append(Message(
            id=p.stem, sender=str(msg.get("From", "")), subject=str(msg.get("Subject", "")),
            body=body or "", attachments=atts))
    return out
