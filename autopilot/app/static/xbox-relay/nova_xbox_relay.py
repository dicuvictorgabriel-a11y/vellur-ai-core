#!/usr/bin/env python3
"""NOVA Xbox home relay (docs/XBOX.md) — runs on a PC in the same home network as the Xbox.

It connects OUT to NOVA over HTTPS (nothing listens, no port is opened, the console is never exposed), asks for jobs,
and talks to the console's Device Portal on the local network with openappx (pinned certificate). The Device Portal
username and password are typed here once and kept on this PC only (Windows: DPAPI, current user); they are never sent
to NOVA, printed or written to logs.

  python nova_xbox_relay.py pair      # NOVA address + one-time pairing code + console address/credentials
  python nova_xbox_relay.py run       # keep working (Ctrl+C stops)
  python nova_xbox_relay.py check     # one console diagnosis, printed
  python nova_xbox_relay.py unity-setup --root D:\\NovaUnity   # optional: Unity development host (nova_unity_host.py)
  python nova_xbox_relay.py pair --unity-only   # no Xbox: pair for the Unity development host only

What it will do: trust NOVA's signing certificate on the console, install/update NOVA's packages, launch and stop
them, read the process list and take a screenshot; when the owner approves it in NOVA, trust the console's new Device
Portal certificate (it changes when the console restarts into Developer Mode). What it never does: uninstall apps, touch saved data, change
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

VERSION = "1.6.2"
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
def device_fingerprint(host: str, port: int, timeout: float = 5) -> str:
    """SHA-256 of the Device Portal certificate (to pin it). Run on the trusted home network."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as s, ctx.wrap_socket(s, server_hostname=host) as t:
        return hashlib.sha256(t.getpeercert(binary_form=True)).hexdigest()


class Console:
    def __init__(self, cfg: dict, portal_cls=None):
        c = cfg["console"]
        self.host, self.port, self.pin = c["host"], int(c.get("port") or 11443), c.get("pin_sha256", "")
        self.user, self.password = c.get("user", ""), unseal(c.get("password", "")) if c.get("password") else ""
        self.identity = c.get("identity") or {}
        if portal_cls is None:
            from openappx.deploy import DevicePortal as portal_cls
        self.dp = portal_cls(f"https://{self.host}:{self.port}", self.user, self.password, pin_sha256=self.pin or None,
                             timeout=30)

    def get(self, path: str):
        status, body = self.dp._open(urllib.request.Request(self.dp._url(path)))
        return body

    def get_json(self, path: str) -> dict:
        return json.loads(self.get(path) or b"{}")

    def diagnose(self) -> dict:
        out = {"address": f"{self.host}:{self.port}", "checked_at": time.time(), "reachable": False, "auth": None,
               "pin_ok": None, "identity_ok": None, "dev_mode": None}
        try:
            fp = device_fingerprint(self.host, self.port)
        except OSError as e:
            out["detail"] = (f"no answer from {self.host}:{self.port} ({e.__class__.__name__}): the console may be off, in "
                             "Retail Mode (Device Portal exists only in Developer Mode), or its address changed")
            return out
        out["reachable"] = True
        out["fingerprint"] = fp
        out["pin_ok"] = (fp == self.pin) if self.pin else None
        if self.pin and fp != self.pin:
            out["detail"] = (f"the Device Portal certificate changed (saved {self.pin[:12]}…, now {fp[:12]}…); nothing was "
                             "sent to it. This is normal after the console restarts into Developer Mode: approve the new "
                             "certificate in NOVA (Settings -> Xbox console)")
            return out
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

    def probe(self) -> dict:
        """Read-only capability probe (docs/LIVE-GAME-STUDIO.md): which Device Portal endpoints this console answers in
        its current mode, how fast screenshots arrive, and the performance counters. Only GET requests; nothing is
        started, stopped, injected or changed. Bodies are not kept except small, whitelisted facts."""
        out = []
        for path, keep in PROBE_ENDPOINTS:
            t0 = time.monotonic()
            row = {"path": path}
            try:
                body = self.get(path) or b""
                row.update(ok=True, ms=int((time.monotonic() - t0) * 1000), bytes=len(body))
                if keep:
                    try:
                        data = json.loads(body)
                        row["facts"] = _pick(data, keep)
                    except ValueError:
                        pass
            except Exception as e:  # noqa: BLE001 — the status is the finding
                msg = str(e)
                m = re.search(r"\b(\d{3})\b", msg)
                row.update(ok=False, ms=int((time.monotonic() - t0) * 1000), status=int(m.group(1)) if m else None,
                           error=msg[:160])
            out.append(row)
        shots = []
        for _ in range(int(os.environ.get("NOVA_RELAY_PROBE_SHOTS", "5"))):
            t0 = time.monotonic()
            try:
                png = self.screenshot()
                shots.append({"ms": int((time.monotonic() - t0) * 1000), "bytes": len(png)})
            except Exception as e:  # noqa: BLE001
                shots.append({"error": str(e)[:160]})
                break
        good = [s["ms"] for s in shots if "ms" in s]
        return {"endpoints": out, "screenshots": shots,
                "screenshot_fps": round(1000.0 / (sum(good) / len(good)), 2) if good else 0.0}


# Read-only Device Portal endpoints for the capability probe: (path, JSON keys worth keeping). Paths from the public
# Windows/Xbox Device Portal documentation (xboxoneresearch wiki, device-portal.md).
PROBE_ENDPOINTS = (
    ("/api/os/info", ("OsVersion", "OsEdition", "ComputerName")),
    ("/ext/xbox/info", ("OsVersion", "OsEdition", "ConsoleType", "SandboxId", "DevkitType")),
    ("/api/resourcemanager/systemperf", ("CpuLoad", "AvailablePages", "CommitLimit", "TotalPages", "GPUData")),
    ("/ext/app/runningtitle", ("TitleName", "PackageFullName", "Aumid")),
    ("/ext/remoteinput/controllers", ()),
    ("/api/etw/providers", ()),
    ("/api/wer/reports", ()),
)


def _pick(data, keys):
    if not isinstance(data, dict):
        return None
    out = {}
    for k in keys:
        if k in data:
            v = data[k]
            out[k] = v if isinstance(v, (int, float, bool)) or v is None else str(v)[:120]
    return out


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
    if action == "probe":
        pr = console.probe()
        answered = sum(1 for e in pr["endpoints"] if e.get("ok"))
        return {"ok": True, "probe": pr, "detail": f"{answered} of {len(pr['endpoints'])} endpoints answered; screenshots "
                                                   f"at {pr['screenshot_fps']} per second"}
    return {"ok": False, "detail": f"unknown action {action}"}


def trust_certificate(cfg: dict, wanted: str, console_factory=Console) -> dict:
    """Pin the console's new Device Portal certificate, approved by the owner in NOVA. Only the exact fingerprint the
    owner saw is accepted, and only if the same console (machine name) answers behind it; otherwise nothing changes."""
    if not cfg.get("console"):
        return {"ok": False, "detail": NO_CONSOLE["detail"]}
    c = cfg["console"]
    wanted = wanted.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", wanted):
        return {"ok": False, "detail": "no valid certificate fingerprint in the request; nothing changed"}
    try:
        fp = device_fingerprint(c["host"], int(c.get("port") or 11443))
    except OSError as e:
        return {"ok": False, "detail": f"the console does not answer ({e.__class__.__name__}); nothing changed"}
    if fp == c.get("pin_sha256"):
        return {"ok": True, "detail": "the console's certificate is already trusted"}
    if fp != wanted:
        return {"ok": False, "detail": f"the console now shows another certificate ({fp[:12]}…) than the one approved "
                                       f"({wanted[:12]}…); nothing changed. Run a diagnosis and look again."}
    old = dict(c)
    c["pin_sha256"] = fp
    diag = console_factory(cfg).diagnose()
    if diag.get("identity_ok") is False:
        cfg["console"] = old
        return {"ok": False, "detail": f"a different device answers with this certificate ({diag.get('machine_name')}); "
                                       "nothing changed"}
    if diag.get("machine_name") and not (c.get("identity") or {}).get("machine_name"):
        c["identity"] = {"machine_name": diag["machine_name"]}
    save_config(cfg)
    return {"ok": True, "detail": f"trusted the console's new certificate {fp[:12]}… "
                                  f"({diag.get('machine_name') or 'console'}: {diag.get('auth') or 'no answer'})"}


NO_CONSOLE = {"reachable": False, "detail": "no console on this relay (paired for the Unity development host only)"}


def unity_host(cfg: dict):
    """The optional Unity development host (nova_unity_host.py next to this file), or None."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from nova_unity_host import UnityHost
    except ImportError:
        return None
    return UnityHost(cfg)


def cycle(nova: Nova, cfg: dict, console_factory=Console, host_factory=unity_host) -> tuple[int, list]:
    """One poll: heartbeat with a console diagnosis, then the jobs NOVA hands out. Returns (next interval, results)."""
    try:
        if not cfg.get("console"):
            console, diag = None, dict(NO_CONSOLE)
        else:
            console = console_factory(cfg)
            diag = console.diagnose()
    except Exception as e:  # noqa: BLE001
        console, diag = None, {"reachable": False, "detail": f"relay error: {str(e)[:200]}"}
    host = host_factory(cfg)
    try:
        unity = host.status() if host else {"enabled": False, "missing": True}
    except Exception as e:  # noqa: BLE001 — the console part keeps working
        unity = {"enabled": False, "error": str(e)[:200]}
    import openappx
    reply = nova.request("POST", "/autopilot/api/xbox/relay/poll", {
        "version": VERSION, "platform": f"{platform.system()} {platform.release()}",
        "openappx": getattr(openappx, "__version__", "?"), "console": diag,
        "cert_installed": bool(cfg.get("trusted_certs")), "unity": unity})
    results = []
    for job in reply.get("jobs") or []:
        log(f"job {job['id']}: {job['action']}")
        try:
            if job["action"].startswith("unity_"):
                res = host.run(job["action"], job.get("unity") or {}) if host else \
                    {"ok": False, "detail": "this relay has no Unity host module (update the relay kit)"}
                if host and host.cfg.pop("_dirty", None):
                    save_config(cfg)
            elif job["action"] == "trust_certificate":
                res = trust_certificate(cfg, str(job.get("fingerprint") or ""), console_factory)
            else:
                res = run_job(job, nova, console, cfg) if console else {"ok": False, "detail": diag.get("detail", "")}
        except Exception as e:  # noqa: BLE001 — reported once, never retried here
            res = {"ok": False, "detail": f"{e.__class__.__name__}: {str(e)[:400]}"}
        res.pop("diagnostics", None)
        nova.request("POST", f"/autopilot/api/xbox/relay/jobs/{job['id']}/result", res, timeout=120)
        log(f"job {job['id']}: {'ok' if res.get('ok') else 'failed'} — {res.get('detail', '')}")
        results.append(res)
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
    cfg = {"nova": url, "token": seal(reply["token"]), "relay_id": reply["relay_id"], "console": None}
    # The code is used up now: save the pairing first, so a console that is off never wastes it (Unity host works without).
    save_config(cfg)
    if a.unity_only:
        print("Paired for the Unity development host only (no Xbox). Next: unity-setup --root <folder>.")
        return 0
    c = reply.get("console") or {}
    host = (a.host or c.get("host") or input("Console address (Dev Home shows it, e.g. 192.168.1.134; empty = no Xbox now): ")).strip()
    if not host:
        print("Paired without a console (Unity development host only). Pair again later to add the Xbox.")
        return 0
    port = int(a.port or c.get("port") or 11443)
    try:
        fp = device_fingerprint(host, port)
    except OSError as e:
        print(f"The console at {host}:{port} does not answer ({e.__class__.__name__}). Paired without a console: the Unity "
              "development host works; pair again with the Xbox on to add it.")
        return 0
    print(f"Device Portal certificate SHA-256: {fp}")
    if c.get("pin_sha256") and c["pin_sha256"] != fp:
        print("This does not match the fingerprint saved in NOVA. Stopping: check the console address.")
        return 1
    user = a.user or input("Device Portal username (set in Dev Home -> Remote Access): ").strip()
    password = os.environ.get("NOVA_RELAY_DEVICE_PASSWORD") or getpass.getpass("Device Portal password (stays on this PC): ")
    cfg["console"] = {"host": host, "port": port, "pin_sha256": fp, "user": user, "password": seal(password)}
    diag = Console(cfg).diagnose()
    if diag.get("auth") == "ok":
        cfg["console"]["identity"] = {"machine_name": diag.get("machine_name")}
    save_config(cfg)
    print(f"Paired. Console: {diag.get('machine_name') or '?'} — {diag.get('detail') or 'Device Portal answered'}")
    return 0


def cmd_repin(a) -> int:
    """Trust the console's current Device Portal certificate after the owner confirms it (e.g. after Dev Home changes)."""
    cfg = load_config()
    if not cfg.get("console"):
        print(NO_CONSOLE["detail"])
        return 1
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
    cfg = load_config()
    print(json.dumps(Console(cfg).diagnose() if cfg.get("console") else NO_CONSOLE, indent=1))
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
    log(f"NOVA Xbox relay {VERSION} → {cfg['nova']} (console {(cfg.get('console') or {}).get('host') or 'none: Unity host only'})")
    while True:
        try:
            if CONFIG.stat().st_mtime != seen:   # `repin` or a manual change: use it without a restart
                cfg, seen = load_config(), CONFIG.stat().st_mtime
                nova = Nova(cfg["nova"], unseal(cfg["token"]))
                log(f"settings reloaded (console {(cfg.get('console') or {}).get('host') or 'none: Unity host only'})")
            interval, _ = cycle(nova, cfg)
            backoff = 10
            time.sleep(max(5, interval))
            if a.once:
                return 0
        except urllib.error.HTTPError as e:
            if e.code == 401:
                log("NOVA no longer accepts this relay (revoked): pair again")
                return 1
            log(f"NOVA answered HTTP {e.code}; next try in {backoff}s")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"NOVA unreachable ({e.__class__.__name__}); next try in {backoff}s")
        if a.once:
            return 1
        time.sleep(backoff)
        backoff = min(MAX_BACKOFF, backoff * 2)


def cmd_unity_setup(a) -> int:
    """Turn the Unity development host on (or off) for one folder that holds NOVA's project checkouts."""
    cfg = load_config()
    if a.off:
        cfg["unity_host"] = {"enabled": False}
        save_config(cfg)
        print("Unity development host: off")
        return 0
    root = Path(a.root).expanduser().resolve()
    home = Path.home().resolve()
    if root in (home, Path(root.anchor)) or root in home.parents:
        print("Choose a dedicated folder (for example D:\\NovaUnity), not your home folder or a drive root.")
        return 2
    root.mkdir(parents=True, exist_ok=True)
    keep = (cfg.get("unity_host") or {}).get("projects") or []
    cfg["unity_host"] = {"enabled": True, "root": str(root), "projects": keep}
    save_config(cfg)
    print(f"Unity development host: on, projects in {root}. Restart the relay (run xbox-relay.ps1 again).")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair")
    for opt in ("--nova", "--code", "--host", "--user"):
        p.add_argument(opt)
    p.add_argument("--port", type=int)
    p.add_argument("--unity-only", action="store_true", help="no Xbox: pair for the Unity development host only")
    sub.add_parser("check")
    sub.add_parser("repin").add_argument("--yes", action="store_true", help="do not ask (only on your home network)")
    r = sub.add_parser("run")
    r.add_argument("--once", action="store_true")
    u = sub.add_parser("unity-setup")
    u.add_argument("--root", default="")
    u.add_argument("--off", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "unity-setup" and not a.off and not a.root:
        ap.error("unity-setup needs --root <folder> (or --off)")
    return {"pair": cmd_pair, "check": cmd_check, "repin": cmd_repin, "run": cmd_run,
            "unity-setup": cmd_unity_setup}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
