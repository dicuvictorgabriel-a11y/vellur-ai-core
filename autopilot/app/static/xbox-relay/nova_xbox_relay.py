#!/usr/bin/env python3
"""NOVA Xbox home relay (docs/XBOX.md) — runs on a PC in the same home network as the Xbox.

It connects OUT to NOVA over HTTPS (nothing listens, no port is opened, the console is never exposed), asks for jobs,
and talks to the console's Device Portal on the local network with openappx (pinned certificate). The Device Portal
username and password are typed here once and kept on this PC only (Windows: DPAPI, current user); they are never sent
to NOVA, printed or written to logs.

  python nova_xbox_relay.py pair      # NOVA address + one-time pairing code + console address/credentials
  python nova_xbox_relay.py run       # keep working (Ctrl+C stops)
  python nova_xbox_relay.py check     # one console diagnosis, printed
  python nova_xbox_relay.py repin     # trust the console's current certificate (asks first)

Unattended by design: when the console restarts (or switches modes) it makes a new Device Portal certificate and may
get a new address from the router. With no Device Portal password stored, the relay accepts the new certificate or
address only if the console proves it is the same console (issuer "Microsoft Windows Web Management … (<name>)" and
the machine name recorded at pairing), on the home network. With a password stored it never sends it to an unproven
device: run `repin`. New relay versions are downloaded from the NOVA it is paired with (HTTPS, SHA-256 checked).

What it will do: trust NOVA's signing certificate on the console, install/update NOVA's packages, launch and stop
them, read the process list and take a screenshot. What it never does: uninstall apps, touch saved data, change
console settings or modes. Jobs are executed once; failures are reported, never retried in a loop.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import platform
import re
import socket
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "1.1.0"
CONFIG_DIR = Path(os.environ.get("NOVA_RELAY_HOME")
                  or (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home()) / "NOVA" / "xbox-relay"))
CONFIG = CONFIG_DIR / "config.json"
MAX_BACKOFF = 300
SECRET_KEYS = ("token", "password")


# ── secrets on this PC ────────────────────────────────────────────────────────────────────────────────────────────
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(dst))   # CRYPTPROTECT_UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def seal(value: str) -> str:
    if os.name == "nt":
        return "dpapi:" + base64.b64encode(_dpapi(value.encode(), True)).decode()
    return "plain:" + value          # other systems: the config file itself is 0600 (tests, Linux PCs)


def unseal(value: str) -> str:
    if value.startswith("dpapi:"):
        return _dpapi(base64.b64decode(value[6:]), False).decode()
    return value[6:] if value.startswith("plain:") else value


def load_config() -> dict:
    if not CONFIG.is_file():
        raise SystemExit(f"not paired yet: run `{Path(sys.argv[0]).name} pair` first")
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    old = os.umask(0o077) if os.name != "nt" else None
    try:
        tmp.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    finally:
        if old is not None:
            os.umask(old)
    os.replace(tmp, CONFIG)


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    if sys.stdout is not None:            # pythonw (started at sign-in) has no console: write a small log file instead
        print(line, flush=True)
        return
    f = CONFIG_DIR / "relay.log"
    if f.exists() and f.stat().st_size > 1_000_000:
        os.replace(f, f.with_suffix(".log.1"))
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


# ── NOVA (HTTPS, normal certificate validation) ───────────────────────────────────────────────────────────────────
class Nova:
    def __init__(self, url: str, token: str = "", opener=None):
        self.url, self.token = url.rstrip("/"), token
        self.open = opener or urllib.request.urlopen

    def request(self, method: str, path: str, body=None, raw=False, timeout=60):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method)
        req.add_header("content-type", "application/json")
        req.add_header("user-agent", f"nova-xbox-relay/{VERSION}")
        if self.token:
            req.add_header("authorization", f"Bearer {self.token}")
        with self.open(req, timeout=timeout) as r:
            payload = r.read()
        return payload if raw else json.loads(payload or b"{}")


# ── the console (Device Portal over the home network, pinned certificate, via openappx) ───────────────────────────
ISSUER_RE = re.compile(r"^Microsoft Windows Web Management.*\((?P<name>[^()]+)\)$")
RESCAN_EVERY = 600            # seconds between searches for a console that stopped answering at its address


def _issuer_cn(der: bytes) -> str:
    """The issuer's common name of a certificate (stdlib only; empty if it cannot be read)."""
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
            f.write(ssl.DER_cert_to_PEM_cert(der))
        try:
            d = ssl._ssl._test_decode_cert(f.name)  # noqa: SLF001 — CPython's own decoder, no extra dependency
        finally:
            os.unlink(f.name)
        return next((v for rdn in d.get("issuer", ()) for k, v in rdn if k == "commonName"), "")
    except Exception:  # noqa: BLE001
        return ""


def peer_cert(host: str, port: int, timeout: float = 5) -> tuple[str, str]:
    """(SHA-256, issuer common name) of the certificate the Device Portal presents. Nothing is sent to it."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as s, ctx.wrap_socket(s, server_hostname=host) as t:
        der = t.getpeercert(binary_form=True)
    return hashlib.sha256(der).hexdigest(), _issuer_cn(der)


def device_fingerprint(host: str, port: int, timeout: float = 5) -> str:
    """SHA-256 of the Device Portal certificate (to pin it). Run on the trusted home network."""
    return peer_cert(host, port, timeout)[0]


_last_scan = {"at": 0.0}


def rescan_due() -> bool:
    if time.time() - _last_scan["at"] < RESCAN_EVERY:
        return False
    _last_scan["at"] = time.time()
    return True


def _private_ipv4(host: str) -> bool:
    import ipaddress
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.version == 4 and ip.is_private and not ip.is_loopback


def neighbours(host: str) -> list[str]:
    """The other addresses of the console's home subnet (/24), where the router may have moved it."""
    if not _private_ipv4(host):
        return []
    base = host.rsplit(".", 1)[0]
    return [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != host]


class Console:
    def __init__(self, cfg: dict, portal_cls=None):
        c = cfg["console"]
        self.host, self.port, self.pin = c["host"], int(c.get("port") or 11443), c.get("pin_sha256", "")
        self.user, self.password = c.get("user", ""), unseal(c.get("password", "")) if c.get("password") else ""
        self.identity = c.get("identity") or {}
        if portal_cls is None:
            from openappx.deploy import DevicePortal as portal_cls
        self.portal_cls = portal_cls
        self.dp = self._portal(self.host, self.pin)
        self.renewed: dict = {}       # what changed by itself (new certificate / address); the caller saves it

    def _portal(self, host: str, pin: str):
        return self.portal_cls(f"https://{host}:{self.port}", self.user, self.password, pin_sha256=pin or None, timeout=30)

    def proves_identity(self, host: str, fp: str, issuer: str) -> bool:
        """The device at host is the paired console: its certificate is the console's own (issuer names the paired
        machine) and the Device Portal reports that machine name. Only without a stored password: nothing secret is
        sent to a device before it is proven."""
        name = self.identity.get("machine_name", "")
        m = ISSUER_RE.match(issuer or "")
        if self.password or not name or not m or m.group("name").strip().lower() != name.lower():
            return False
        try:
            status, body = (dp := self._portal(host, fp))._open(urllib.request.Request(dp._url("/api/os/machinename")))
            return (json.loads(body or b"{}").get("ComputerName") or "").lower() == name.lower()
        except Exception:  # noqa: BLE001
            return False

    def rediscover(self) -> tuple[str, str, str] | None:
        """Look for the paired console elsewhere on the home subnet: (host, fingerprint, issuer) or None."""
        from concurrent.futures import ThreadPoolExecutor

        def probe(h):
            try:
                fp, issuer = peer_cert(h, self.port, timeout=0.6)
            except OSError:
                return None
            return (h, fp, issuer) if ISSUER_RE.match(issuer or "") else None
        with ThreadPoolExecutor(max_workers=48) as pool:
            for found in pool.map(probe, neighbours(self.host)):
                if found and self.proves_identity(*found):
                    return found
        return None

    def adopt(self, host: str, fp: str) -> None:
        self.host, self.pin = host, fp
        self.dp = self._portal(host, fp)

    def get(self, path: str):
        status, body = self.dp._open(urllib.request.Request(self.dp._url(path)))
        return body

    def get_json(self, path: str) -> dict:
        return json.loads(self.get(path) or b"{}")

    def diagnose(self) -> dict:
        out = {"address": f"{self.host}:{self.port}", "checked_at": time.time(), "reachable": False, "auth": None,
               "pin_ok": None, "identity_ok": None, "dev_mode": None}
        try:
            fp, issuer = peer_cert(self.host, self.port)
        except OSError as e:
            found = self.rediscover() if rescan_due() else None
            if not found:
                out["detail"] = (f"no answer from {self.host}:{self.port} ({e.__class__.__name__}): the console may be off, "
                                 "in Retail Mode (Device Portal exists only in Developer Mode), or its address changed")
                return out
            old_host = self.host
            self.adopt(found[0], found[1])
            self.renewed.update(host=found[0], pin_sha256=found[1])
            out["address"], out["renewed"] = f"{self.host}:{self.port}", f"console moved from {old_host} to {self.host}"
            fp, issuer = found[1], found[2]
        out["reachable"] = True
        if self.pin and fp != self.pin:
            if not self.proves_identity(self.host, fp, issuer):
                out["pin_ok"] = False
                out["detail"] = (f"the Device Portal certificate changed (saved {self.pin[:12]}…, now {fp[:12]}…) and the "
                                 "device could not prove it is the paired console; nothing was sent to it. "
                                 "On your home network run: nova_xbox_relay.py repin")
                return out
            self.adopt(self.host, fp)                      # the console restarted and made a new certificate
            self.renewed["pin_sha256"] = fp
            out["renewed"] = (out.get("renewed", "") + "; " if out.get("renewed") else "") + "new console certificate accepted"
        out["pin_ok"] = (fp == self.pin) if self.pin else None
        try:
            info = self.get_json("/api/os/info")
            name = (self.get_json("/api/os/machinename") or {}).get("ComputerName", "")
            fam = (self.get_json("/api/os/devicefamily") or {}).get("DeviceType", "")
        except Exception as e:  # noqa: BLE001 — openappx DeviceError carries a readable message
            msg = str(e)
            out["auth"] = "required" if "401" in msg else "failed"
            out["detail"] = msg[:300]
            return out
        out.update(auth="ok", dev_mode=True, os_version=info.get("OsVersion") or info.get("OsEdition", ""),
                   machine_name=name, device_family=fam)
        if self.identity.get("machine_name"):
            out["identity_ok"] = self.identity["machine_name"] == name
            if not out["identity_ok"]:
                out["detail"] = f"a different device answers at this address ({name}); nothing will be deployed"
        return out

    def package_full_name(self, identity: str, version: str = "") -> str:
        for p in (self.dp.packages() or []):
            pfn = p.get("PackageFullName", "")
            if pfn.startswith(identity + "_") and (not version or f"_{version}_" in pfn):
                return pfn
        return ""

    def running(self, pfn: str) -> bool:
        procs = (self.get_json("/api/resourcemanager/processes") or {}).get("Processes") or []
        return any(p.get("PackageFullName") == pfn for p in procs)

    def screenshot(self) -> bytes:
        return self.get("/ext/screenshot?download=false")


# ── jobs ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def run_job(job: dict, nova: Nova, console: Console, cfg: dict) -> dict:
    """One job, executed once. Returns the result NOVA records (no credentials in it)."""
    action, b = job["action"], job.get("build") or {}
    diag = console.diagnose()
    if action == "diagnose":
        return {"ok": bool(diag.get("auth") == "ok" and diag.get("identity_ok") is not False), "detail": diag.get("detail") or "console answered", "diagnostics": diag}
    if not diag.get("reachable") or diag.get("auth") != "ok" or diag.get("pin_ok") is False or diag.get("identity_ok") is False:
        return {"ok": False, "detail": "console not ready: " + (diag.get("detail") or str(diag.get("auth")))}
    logs = []
    if action == "deploy":
        cert = job.get("certificate") or {}
        if cert and cert.get("thumbprint") not in cfg.setdefault("trusted_certs", []):
            data = nova.request("GET", cert["url"], raw=True)
            if hashlib.sha1(data).hexdigest().upper() != cert["thumbprint"]:
                return {"ok": False, "detail": "the downloaded certificate does not match NOVA's thumbprint"}
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "nova-xbox.cer"
                p.write_bytes(data)
                console.dp.install_certificate(p)
            cfg["trusted_certs"].append(cert["thumbprint"])
            save_config(cfg)
            logs.append(f"trusted NOVA's signing certificate {cert['thumbprint'][:12]}… on the console")
        data = nova.request("GET", b["package_url"], raw=True, timeout=600)
        if hashlib.sha256(data).hexdigest() != b.get("sha256"):
            return {"ok": False, "detail": "the downloaded package does not match NOVA's SHA-256; not installed"}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / f"{b['identity']}_{b['version']}_x64.msix"
            p.write_bytes(data)
            console.dp.install(p)
            state = console.dp.wait_for_install(timeout=600)
        if state.failed or not state.done:
            return {"ok": False, "detail": f"the console refused the package: {state.message or state.phase or 'timed out'}",
                    "log": "\n".join(logs)}
        pfn = console.package_full_name(b["identity"], b["version"])
        logs.append(f"installed {pfn or b['identity']} ({len(data) // 1024} KiB); other apps and saved data untouched")
        return {"ok": bool(pfn), "package_full_name": pfn, "detail": f"installed {pfn}" if pfn else
                "install reported success but the package is not listed", "log": "\n".join(logs)}
    pfn = console.package_full_name(b.get("identity", ""), b.get("version", ""))
    if action in ("launch", "stop", "screenshot") and b and not pfn:
        return {"ok": False, "detail": f"{b.get('identity')} {b.get('version')} is not installed on the console"}
    if action == "launch":
        console.dp.start_app(pfn, b.get("app_id") or "Game")
        time.sleep(float(os.environ.get("NOVA_RELAY_LAUNCH_WAIT", "4")))
        up = console.running(pfn)
        res = {"ok": True, "running": up, "detail": ("started; the game's process is running" if up else
                                                      "start accepted, but no process of the package is running")}
        try:
            res["screenshot"] = base64.b64encode(console.screenshot()).decode()
        except Exception as e:  # noqa: BLE001 — a screenshot is evidence, not required
            res["log"] = f"screenshot unavailable: {str(e)[:200]}"
        return res
    if action == "stop":
        console.dp.stop_app(pfn)
        return {"ok": True, "detail": f"stopped {pfn}"}
    if action == "screenshot":
        return {"ok": True, "detail": "screenshot of the TV picture", "screenshot": base64.b64encode(console.screenshot()).decode()}
    return {"ok": False, "detail": f"unknown action {action}"}


class Restart(Exception):
    """A newer relay was installed: start it in place of this one."""


def _version(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3])


def self_update(nova: Nova, offer: dict) -> None:
    """Install a newer relay offered by the paired NOVA (same HTTPS channel, SHA-256 and syntax checked first)."""
    if not offer.get("version") or _version(offer["version"]) <= _version(VERSION) or not offer.get("sha256"):
        return
    me = Path(__file__).resolve()
    src = nova.request("GET", "/autopilot/api/xbox/relay/script", raw=True, timeout=120)
    if hashlib.sha256(src).hexdigest() != offer["sha256"]:
        log(f"relay {offer['version']} offered, but the download does not match its SHA-256; keeping {VERSION}")
        return
    try:
        compile(src, str(me), "exec")
    except SyntaxError:
        log(f"relay {offer['version']} offered, but it does not compile; keeping {VERSION}")
        return
    tmp = me.with_suffix(".new")
    tmp.write_bytes(src)
    try:
        os.replace(me, me.with_suffix(".bak"))
    except OSError:
        pass
    os.replace(tmp, me)
    log(f"relay updated {VERSION} -> {offer['version']}; restarting")
    raise Restart()


def restart_self() -> None:          # replaced in tests
    args = [sys.executable, str(Path(__file__).resolve()), "run"]
    if os.name == "nt":
        import subprocess
        subprocess.Popen(args, close_fds=True, creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_PROCESS_GROUP
        os._exit(0)
    os.execv(sys.executable, args)


def cycle(nova: Nova, cfg: dict, console_factory=Console) -> tuple[int, list]:
    """One poll: heartbeat with a console diagnosis, then the jobs NOVA hands out. Returns (next interval, results)."""
    try:
        console = console_factory(cfg)
        diag = console.diagnose()
        if getattr(console, "renewed", None):           # new certificate / address proven by the console itself
            cfg["console"].update(console.renewed)
            save_config(cfg)
            log(f"console: {diag.get('renewed')} ({console.host}, certificate {console.pin[:12]}…)")
            console.renewed = {}
    except Exception as e:  # noqa: BLE001
        console, diag = None, {"reachable": False, "detail": f"relay error: {str(e)[:200]}"}
    import openappx
    reply = nova.request("POST", "/autopilot/api/xbox/relay/poll", {
        "version": VERSION, "platform": f"{platform.system()} {platform.release()}",
        "openappx": getattr(openappx, "__version__", "?"), "console": diag,
        "cert_installed": bool(cfg.get("trusted_certs"))})
    results = []
    for job in reply.get("jobs") or []:
        log(f"job {job['id']}: {job['action']}")
        try:
            res = run_job(job, nova, console, cfg) if console else {"ok": False, "detail": diag.get("detail", "")}
        except Exception as e:  # noqa: BLE001 — reported once, never retried here
            res = {"ok": False, "detail": f"{e.__class__.__name__}: {str(e)[:400]}"}
        res.pop("diagnostics", None)
        nova.request("POST", f"/autopilot/api/xbox/relay/jobs/{job['id']}/result", res, timeout=120)
        log(f"job {job['id']}: {'ok' if res.get('ok') else 'failed'} — {res.get('detail', '')}")
        results.append(res)
    self_update(nova, reply.get("relay") or {})      # after this poll's jobs, so none is left half done
    return int(reply.get("poll_interval") or 10), results


PAIRING_CODE = re.compile(r"^[0-9A-Fa-f]{4}(-?[0-9A-Fa-f]{4}){2}$")


def nova_address(text: str) -> tuple[str, str]:
    """(url, problem): the NOVA address as typed, with https:// added to a bare host name."""
    text = text.strip().rstrip("/")
    if PAIRING_CODE.match(text):
        return "", "That is the pairing code; it is asked next. First type NOVA's web address (e.g. https://ai.example.com)."
    if text.lower().startswith("http://"):
        return "", "NOVA must be reached over https://"
    if text and "://" not in text and "." in text and " " not in text:
        text = "https://" + text
    if not text.lower().startswith("https://") or "." not in text:
        return "", "Type NOVA's web address, the one you open in the browser (e.g. https://ai.example.com)."
    return text, ""


def cmd_pair(a) -> int:
    url, problem = nova_address(a.nova) if a.nova else ("", "")
    for _ in range(0 if a.nova else 3):
        url, problem = nova_address(input("NOVA address, as in your browser (e.g. https://ai.example.com): "))
        if url:
            break
        print(problem)
    if not url:
        print(problem or "No NOVA address given.")
        return 2
    code = (a.code or input("Pairing code from NOVA (Settings -> Xbox console -> Pair a relay): ")).strip().upper()
    if re.fullmatch(r"[0-9A-F]{12}", code):
        code = "-".join(code[i:i + 4] for i in (0, 4, 8))
    reply = Nova(url).request("POST", "/autopilot/api/xbox/relay/pair", {"code": code, "name": socket.gethostname()[:40]})
    c = reply.get("console") or {}
    host = (a.host or c.get("host") or input("Console address (Dev Home shows it, e.g. 192.168.1.134): ")).strip()
    port = int(a.port or c.get("port") or 11443)
    fp = device_fingerprint(host, port)
    print(f"Device Portal certificate SHA-256: {fp}")
    if c.get("pin_sha256") and c["pin_sha256"] != fp:
        print("This does not match the fingerprint saved in NOVA. Stopping: check the console address.")
        return 1
    user = a.user or input("Device Portal username (set in Dev Home -> Remote Access): ").strip()
    password = os.environ.get("NOVA_RELAY_DEVICE_PASSWORD") or getpass.getpass("Device Portal password (stays on this PC): ")
    cfg = {"nova": url, "token": seal(reply["token"]), "relay_id": reply["relay_id"],
           "console": {"host": host, "port": port, "pin_sha256": fp, "user": user, "password": seal(password)}}
    diag = Console(cfg).diagnose()
    if diag.get("auth") == "ok":
        cfg["console"]["identity"] = {"machine_name": diag.get("machine_name")}
    save_config(cfg)
    print(f"Paired. Console: {diag.get('machine_name') or '?'} — {diag.get('detail') or 'Device Portal answered'}")
    return 0


def cmd_repin(a) -> int:
    """Trust the console's current Device Portal certificate after the owner confirms it (e.g. after Dev Home changes)."""
    cfg = load_config()
    c = cfg["console"]
    fp = device_fingerprint(c["host"], int(c.get("port") or 11443))
    print(f"Saved:   {c.get('pin_sha256') or '(none)'}")
    print(f"Console: {fp}")
    if fp == c.get("pin_sha256"):
        print("Nothing to do: the console still has the saved certificate.")
        return 0
    if not a.yes and input("Trust the console's current certificate? Only on your home network. [y/N]: ").strip().lower() != "y":
        print("Nothing changed.")
        return 1
    c["pin_sha256"] = fp
    c.pop("identity", None)
    diag = Console(cfg).diagnose()
    if diag.get("auth") == "ok" and diag.get("machine_name"):
        c["identity"] = {"machine_name": diag["machine_name"]}
    save_config(cfg)
    print(f"Saved. Console: {diag.get('machine_name') or '?'} — {diag.get('detail') or 'Device Portal answered'}")
    print("The running relay uses it within a minute (no restart needed).")
    return 0


def cmd_check(a) -> int:
    print(json.dumps(Console(load_config()).diagnose(), indent=1))
    return 0


def single_instance():
    """Hold a lock for as long as this relay runs, so a second copy (e.g. started twice) stops instead of competing."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    f = open(CONFIG_DIR / "relay.lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def cmd_run(a) -> int:
    lock = single_instance()
    if lock is None:
        log("another NOVA Xbox relay is already running on this PC; this copy stops")
        return 0
    cfg = load_config()
    seen = CONFIG.stat().st_mtime
    nova = Nova(cfg["nova"], unseal(cfg["token"]))
    backoff = 10
    log(f"NOVA Xbox relay {VERSION} → {cfg['nova']} (console {cfg['console']['host']})")
    while True:
        try:
            if CONFIG.stat().st_mtime != seen:   # `repin` or a manual change: use it without a restart
                cfg, seen = load_config(), CONFIG.stat().st_mtime
                nova = Nova(cfg["nova"], unseal(cfg["token"]))
                log(f"settings reloaded (console {cfg['console']['host']})")
            interval, _ = cycle(nova, cfg)
            seen = CONFIG.stat().st_mtime          # the relay's own saves are not "changes from outside"
            backoff = 10
            if a.once:
                return 0
            time.sleep(max(5, interval))
        except Restart:
            lock.close()
            restart_self()
            return 0
        except urllib.error.HTTPError as e:
            if e.code == 401:
                log("NOVA no longer accepts this relay (revoked): pair again")
                return 1
            log(f"NOVA answered HTTP {e.code}; next try in {backoff}s")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"NOVA unreachable ({e.__class__.__name__}); next try in {backoff}s")
        except Exception as e:  # noqa: BLE001 — unattended: log and keep going, never exit on a surprise
            log(f"relay error {e.__class__.__name__}: {str(e)[:300]}; next try in {backoff}s")
        if a.once:
            return 1
        time.sleep(backoff)
        backoff = min(MAX_BACKOFF, backoff * 2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair")
    for opt in ("--nova", "--code", "--host", "--user"):
        p.add_argument(opt)
    p.add_argument("--port", type=int)
    sub.add_parser("check")
    sub.add_parser("repin").add_argument("--yes", action="store_true", help="do not ask (only on your home network)")
    r = sub.add_parser("run")
    r.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    return {"pair": cmd_pair, "check": cmd_check, "repin": cmd_repin, "run": cmd_run}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
