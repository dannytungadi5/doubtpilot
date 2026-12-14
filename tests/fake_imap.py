"""A tiny fake IMAP server for tests and the on-camera demo. It records every command and refuses anything that writes."""
import socketserver, threading, time

class FakeImap(socketserver.StreamRequestHandler):
    """A tiny IMAP server that records every command it receives and refuses anything that writes."""
    def handle(self):
        S = self.server
        self.wfile.write(b"* OK fake imap ready\r\n")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            tag, _, rest = line.decode().strip().partition(" ")
            cmd = rest.split(" ")[0].upper()
            if cmd == "UID":
                cmd = "UID " + rest.split(" ")[1].upper()
            S.seen.append(cmd + ("|" + rest if cmd == "UID FETCH" else ""))
            if S.stall_on and cmd == S.stall_on:
                time.sleep(S.stall_seconds)      # a slow or silent server, for the cancellation tests
            w = self.wfile.write
            if cmd == "CAPABILITY":
                w(b"* CAPABILITY IMAP4rev1\r\n" + f"{tag} OK done\r\n".encode())
            elif cmd == "LOGIN":
                ok = S.password in rest
                w((f"{tag} OK logged in\r\n" if ok else f"{tag} NO bad login\r\n").encode())
            elif cmd in ("EXAMINE", "SELECT"):
                w(f"* {len(S.msgs)} EXISTS\r\n* OK [UIDVALIDITY 77] ok\r\n{tag} OK [READ-ONLY] done\r\n".encode())
            elif cmd == "UID SEARCH":
                uids = " ".join(str(i + 1) for i in range(len(S.msgs)))
                w(f"* SEARCH {uids}\r\n{tag} OK done\r\n".encode())
            elif cmd == "UID FETCH":
                n = int(rest.split(" ")[2]); raw = S.msgs[n - 1]
                w(f"* {n} FETCH (UID {n} BODY[] {{{len(raw)}}}\r\n".encode() + raw + b")\r\n" + f"{tag} OK done\r\n".encode())
            elif cmd == "LOGOUT":
                w(f"* BYE\r\n{tag} OK bye\r\n".encode()); return
            elif cmd == "NOOP":
                w(f"{tag} OK\r\n".encode())
            else:
                S.refused.append(cmd); w(f"{tag} NO not allowed here\r\n".encode())

def serve(msgs, password="s3cret", stall_on=None, stall_seconds=0):
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeImap)
    srv.daemon_threads = True
    srv.msgs, srv.password, srv.seen, srv.refused = msgs, password, [], []
    srv.stall_on, srv.stall_seconds = stall_on, stall_seconds
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def eml(subject, body, sender="billing@supplyco.example"):
    return (f"From: {sender}\r\nSubject: {subject}\r\nContent-Type: text/plain\r\n\r\n{body}\r\n").encode()

