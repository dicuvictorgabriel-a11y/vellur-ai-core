"""A local stand-in for the Xbox Device Portal (HTTPS with a self-signed certificate, Basic auth, the CSRF cookie
handshake) implementing only the endpoints NOVA's relay uses. It records what was asked so tests can prove the relay
never uninstalls anything. It is NOT an Xbox: passing tests against it proves the protocol handling only."""
from __future__ import annotations

import base64
import datetime
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def self_signed(dirpath: Path, machine: str = "XBOX") -> tuple[Path, Path]:
    """Like the console: a leaf for the address, issued by "Microsoft Windows Web Management (Test) (<machine>)".
    Every call makes a new key (the console makes a new certificate when it restarts)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Microsoft Windows Web Management (Test) ({machine})")])
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30)).sign(ca_key, hashes.SHA256()))
    c, k = dirpath / "portal.crt", dirpath / "portal.key"
    c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    k.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    return c, k


class Portal:
    def __init__(self, tmp: Path, user="dev", password="s3cret-pass", machine="XBOX"):
        self.user, self.password, self.machine = user, password, machine
        self.requests: list[tuple[str, str]] = []
        self.packages: list[dict] = [{"PackageFullName": "Microsoft.SomeoneElsesGame_2.0.0.0_x64__8wekyb3d8bbwe",
                                      "Name": "Someone else's game"}]
        self.certs: list[bytes] = []
        self.running: set[str] = set()
        self.refuse_install = False
        self.start_runs = True
        self.tmp = tmp
        cert, key = self_signed(tmp, machine)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        self.ctx = ctx
        portal = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body=b"", ctype="application/json", headers=None):
                self.send_response(code)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _authed(self) -> bool:
                if portal.password is None:          # Remote Access with authentication turned off
                    return True
                want = "Basic " + base64.b64encode(f"{portal.user}:{portal.password}".encode()).decode()
                if self.headers.get("authorization") != want:
                    self._send(401, b'{"Reason":"unauthorized"}')
                    return False
                return True

            def _csrf(self) -> bool:
                tok = self.headers.get("x-csrf-token")
                if not tok or f"CSRF-Token={tok}" not in (self.headers.get("cookie") or ""):
                    self._send(403, b'{"Reason":"csrf"}')
                    return False
                return True

            def _route(self, method):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                portal.requests.append((method, u.path))
                n = int(self.headers.get("content-length") or 0)
                body = self.rfile.read(n) if n else b""
                if not self._authed():
                    return
                if method == "GET" and u.path == "/":
                    return self._send(200, b"<html></html>", "text/html", {"Set-Cookie": "CSRF-Token=tok123; Path=/"})
                if method != "GET" and not self._csrf():
                    return
                if u.path == "/api/os/info":
                    return self._send(200, json.dumps({"OsVersion": "10.0.26100.9662", "OsEdition": "Xbox"}).encode())
                if u.path == "/api/os/machinename":
                    return self._send(200, json.dumps({"ComputerName": portal.machine}).encode())
                if u.path == "/api/os/devicefamily":
                    return self._send(200, json.dumps({"DeviceType": "Windows.Xbox"}).encode())
                if u.path == "/api/app/packagemanager/certificate" and method == "POST":
                    portal.certs.append(body)
                    return self._send(200, b"{}")
                if u.path == "/api/app/packagemanager/package" and method == "POST":
                    if portal.refuse_install:
                        portal.state = {"Code": -2147009281, "Success": False, "Reason": "0x80073CFF signature not trusted"}
                    else:
                        name = q.get("package", ["x.msix"])[0]
                        stem = name.rsplit(".", 1)[0]          # Identity_Version_x64
                        ident, ver = stem.rsplit("_", 2)[0], stem.rsplit("_", 2)[1]
                        pfn = f"{ident}_{ver}_x64__abc123xyz"
                        portal.packages = [p for p in portal.packages if not p["PackageFullName"].startswith(ident + "_")]
                        portal.packages.append({"PackageFullName": pfn, "Name": ident})
                        portal.state = {"Code": 0, "Success": True}
                    return self._send(202, b"")
                if u.path == "/api/app/packagemanager/state":
                    st = getattr(portal, "state", None)
                    return self._send(200, json.dumps(st).encode()) if st else self._send(404, b"")
                if u.path == "/api/app/packagemanager/packages":
                    return self._send(200, json.dumps({"InstalledPackages": portal.packages}).encode())
                if u.path == "/api/app/packagemanager/package" and method == "DELETE":
                    return self._send(500, b'{"Reason":"the mock refuses uninstalls; NOVA must never send one"}')
                if u.path == "/api/taskmanager/app":
                    pfn = base64.b64decode(q["package"][0]).decode()
                    if method == "POST" and portal.start_runs:
                        portal.running.add(pfn)
                    elif method == "DELETE":
                        portal.running.discard(pfn)
                    return self._send(200, b"{}")
                if u.path == "/api/resourcemanager/processes":
                    return self._send(200, json.dumps({"Processes": [{"ImageName": "Game.exe", "PackageFullName": p}
                                                                     for p in portal.running]}).encode())
                if u.path == "/ext/screenshot":
                    return self._send(200, PNG, "image/png")
                return self._send(404, b"{}")

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

            def do_DELETE(self):
                self._route("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


def renew(portal: "Portal", machine: str = "") -> None:
    """The console restarted: same machine, new Device Portal certificate (or another machine's, with machine=...)."""
    cert, key = self_signed(portal.tmp, machine or portal.machine)
    portal.ctx.load_cert_chain(cert, key)
