"""NOVA Project Console: native Xbox builds, signing, the home relay and deployments (docs/XBOX.md).

Flow: an Xbox request runs like any request; NOVA's verification asks the runner for a native build (`nova-xbox`), then
this module fetches the unsigned package, signs it with the installation's own development certificate and keeps it in
the build store. Deployment goes through the owner's **home relay** (xbox/relay/): a small program on a PC in the same
home network that polls NOVA over HTTPS, downloads the signed package and installs/launches it with the console's
Device Portal. The console is never exposed to the internet and its Device Portal credentials never reach NOVA: they
stay on the owner's PC (Windows DPAPI).

Delivery states are tracked separately and never inferred from one another (compilation is not execution):
  implementation → native_build → package_validated → ready → deployed → launched → hardware_verified → owner_accepted
`hardware_verified` and `owner_accepted` are set only by the owner. Jobs are claimed once and never retried
automatically; a job nobody picks up expires and the build stays available.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

PUBLISHER = os.environ.get("NOVA_XBOX_PUBLISHER", "CN=NOVA-Xbox-Developer")
STAGES = ("implementation", "native_build", "package_validated", "ready", "deployed", "launched",
          "hardware_verified", "owner_accepted")
STAGE_LABELS = {"implementation": "Implementation complete", "native_build": "Native build complete",
                "package_validated": "Package validated", "ready": "Ready for deployment", "deployed": "Deployed",
                "launched": "Launched", "hardware_verified": "Hardware verified", "owner_accepted": "Owner accepted"}
OWNER_STAGES = ("hardware_verified", "owner_accepted")
ACTIONS = ("deploy", "launch", "stop", "screenshot", "diagnose", "probe")
RELAY_ACTIONS = ACTIONS + ("install_cert", "trust_certificate")
PROBE_RELAY_VERSION = (1, 2, 0)  # first relay with the read-only capability probe (docs/LIVE-GAME-STUDIO.md)
TRUST_RELAY_VERSION = (1, 1, 0)  # first relay that can trust the console's new certificate when the owner approves it
JOB_CLAIM_TTL = 15 * 60          # a claimed job without a result expires (no automatic retry)
UNITY_CLAIM_TTL = 2 * 3600       # Unity host jobs: a cold project open (first import) can take an hour
JOB_QUEUE_TTL = 24 * 3600        # a queued job nobody picked up expires (console or relay offline)
RELAY_ONLINE_S = 90              # heartbeat age after which the relay counts as offline
PAIRING_TTL = 15 * 60
POLL_INTERVAL = 10
MAX_PACKAGE = 512 * 1024 * 1024
MAX_SHOT = 4 * 1024 * 1024
SHOT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")          # agent playtest captures (NovaPlaytest)
METRIC_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
MAX_VIDEO = 10 * 1024 * 1024          # Live Director recordings (docs/GAME-STUDIO.md)
KEEP_SHOTS, KEEP_VIDEOS = 600, 30      # newest media kept on the server (small VPS disk)
VIDEO_MIME = {"video/mp4": ".mp4", "video/webm": ".webm"}
KEEP_BUILDS = 30                 # per identity; older packages are deleted (records stay)
# Live Game Studio (docs/LIVE-GAME-STUDIO.md): the browser build of the same Godot project, served only to the owner.
MAX_WEB_ZIP = 256 * 1024 * 1024
MAX_WEB_FILES = 400 * 1024 * 1024
WEB_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
             ".pck": "application/octet-stream", ".png": "image/png", ".json": "application/json",
             ".data": "application/octet-stream"}       # .data: Unity WebGL builds (docs/UNITY.md)
WEB_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
# Unity's StreamingAssets folder (Addressables catalogs and bundles of imported projects, docs/GAME-STUDIO.md) is the
# only subfolder a browser build may have: safe path segments (each starts with a letter or digit, so never ".."), at
# most 8 deep, known data types only. Everything else stays flat.
WEB_SUB = re.compile(r"^StreamingAssets(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,120}){1,8}$")
STREAM_TYPES = {".json": "application/json", ".bin": "application/octet-stream", ".hash": "text/plain; charset=utf-8",
                ".bundle": "application/octet-stream", ".bytes": "application/octet-stream", ".txt": "text/plain; charset=utf-8",
                ".png": "image/png", ".jpg": "image/jpeg", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav",
                ".mp4": "video/mp4", ".webm": "video/webm"}
MAX_WEB_COUNT = 4096             # files in all; the top level keeps its limit of 64


def web_type(name: str) -> Optional[str]:
    """The content type of an allowed browser-build file name, or None when the name is not allowed."""
    if WEB_NAME.match(name):
        return WEB_TYPES.get(Path(name).suffix)
    if WEB_SUB.match(name):
        return STREAM_TYPES.get(Path(name).suffix.lower())
    return None
LIVE_TTL = 12 * 3600
# The game is code written by an agent: it is served sandboxed (an opaque origin with no access to the dashboard, its
# cookies or its API) under a short-lived link that only a logged-in owner can mint, like agent previews.
LIVE_HEADERS = {"Content-Security-Policy": "sandbox allow-scripts allow-pointer-lock", "Access-Control-Allow-Origin": "*",
                "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=3600"}
HOST_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$|^[A-Za-z0-9][A-Za-z0-9.-]{0,62}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SCENE_RE = re.compile(r"^Assets/(?!.*\.\.)[A-Za-z0-9 _./()+-]{1,200}\.unity$")
RELAY_KIT = Path(__file__).resolve().parent / "static" / "xbox-relay"
SIGNER = Path(__file__).resolve().parent / "xbox_sign.py"
SIGN_TIMEOUT = 600

SCHEMA = """
CREATE TABLE IF NOT EXISTS xbox_builds (
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, run INTEGER NOT NULL DEFAULT 1,
  created REAL NOT NULL, identity TEXT NOT NULL, name TEXT NOT NULL, version TEXT NOT NULL,
  stages TEXT NOT NULL DEFAULT '{}', facts TEXT NOT NULL DEFAULT '{}', package TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0, purged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS xbox_builds_task ON xbox_builds(task_id, id DESC);
CREATE TABLE IF NOT EXISTS xbox_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, build_id INTEGER, action TEXT NOT NULL, status TEXT NOT NULL,
  created REAL NOT NULL, claimed REAL, finished REAL, relay_id INTEGER, result TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS xbox_jobs_status ON xbox_jobs(status, id);
CREATE TABLE IF NOT EXISTS xbox_relays (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, created REAL NOT NULL,
  last_seen REAL, info TEXT NOT NULL DEFAULT '{}', revoked INTEGER NOT NULL DEFAULT 0);
"""


class XboxError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _loads(s: Any, default: Any) -> Any:
    try:
        return json.loads(s) if isinstance(s, str) and s else default
    except ValueError:
        return default


class Xbox:
    def __init__(self, ctrl, agent):
        self.ctrl, self.agent, self.db = ctrl, agent, ctrl.db
        self.root = Path(ctrl.env.data_dir) / "xbox"
        self.poll_hooks: list = []
        self.fast_until = 0.0
        self._hook_tasks: set = set()
        self.db._c.executescript(SCHEMA)   # additive tables, same pattern as tickets/selfdev
        if "params" not in {c["name"] for c in self.db.all("PRAGMA table_info(xbox_jobs)")}:
            self.db._c.execute("ALTER TABLE xbox_jobs ADD COLUMN params TEXT NOT NULL DEFAULT '{}'")
        self.live_links: dict[str, tuple[int, float]] = {}   # Live Game Studio: token -> (build, expiry), memory only

    # ── signing certificate (per installation; the private key never leaves the controller's data volume) ─────────
    @property
    def _signing(self) -> Path:
        return self.root / "signing"

    def certificate(self, create: bool = False) -> Optional[dict]:
        pfx, cer = self._signing / "nova-xbox.pfx", self._signing / "nova-xbox.cer"
        if not pfx.is_file():
            if not create:
                return None
            try:
                from openappx.sign.signer import make_test_certificate
            except ImportError:
                raise XboxError("unavailable", "signing is not installed on this server (openappx[sign])", 503)
            self._signing.mkdir(parents=True, exist_ok=True)
            os.chmod(self._signing, 0o700)
            old = os.umask(0o077)
            try:
                make_test_certificate(PUBLISHER, pfx, cer)
            finally:
                os.umask(old)
            os.chmod(cer, 0o644)
            self.db.event("info", "xbox", "Xbox signing certificate created", subject=PUBLISHER)
        raw = cer.read_bytes()
        info = {"subject": PUBLISHER, "thumbprint": hashlib.sha1(raw).hexdigest().upper(),
                "sha256": hashlib.sha256(raw).hexdigest(), "not_after": None, "expired": None}
        try:
            from cryptography import x509
            c = x509.load_der_x509_certificate(raw) if raw[:1] == b"\x30" else x509.load_pem_x509_certificate(raw)
            na = c.not_valid_after_utc.timestamp()
            info.update(not_after=na, expired=na < time.time(), subject=c.subject.rfc4514_string())
        except Exception:  # noqa: BLE001 — details are informational
            pass
        return info

    async def _sign(self, src: Path, dst: Path) -> dict:
        """Sign + inspect in a separate process (app/xbox_sign.py): openappx needs several times the package size in
        memory, which must never push the 512 MB controller over its limit (incident 2026-12-05: restart loop)."""
        cert = self.certificate(create=True)
        if cert.get("expired"):
            raise XboxError("certificate_expired", "the Xbox signing certificate expired: create a new one in "
                            "Settings → Xbox console, then trust it on the console again", 409)
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(SIGNER), str(src), str(self._signing / "nova-xbox.pfx"), str(dst),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), SIGN_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise XboxError("sign_timeout", f"signing took longer than {SIGN_TIMEOUT // 60} minutes; stopped")
        if proc.returncode in (-9, 137):
            raise XboxError("sign_memory", f"signing ran out of memory ({src.stat().st_size // 1048576} MB package); "
                            "the controller kept running. Make the package smaller or raise the controller's memory.")
        if proc.returncode != 0:
            tail = err.decode("utf-8", "replace").strip().splitlines()[-1:] or [f"exit code {proc.returncode}"]
            raise XboxError("sign_failed", f"signing failed: {tail[0][:300]}")
        return json.loads(out.decode().strip().splitlines()[-1])

    # ── builds ────────────────────────────────────────────────────────────────────────────────────────────────────
    def next_build_number(self) -> int:
        n = int(self.db.kv_get("xbox_build_counter", 0) or 0) + 1
        self.db.kv_set("xbox_build_counter", n)
        return n

    def task_enabled(self, tid: int) -> bool:
        return bool((self.db.kv_get(f"task_xbox_{tid}", {}) or {}).get("enabled"))

    async def ingest(self, tid: int, run: int, xf: Optional[dict], verdict: Optional[dict] = None,
                     sources: Optional[dict] = None) -> Optional[dict]:
        """Record the native build from verification facts; fetch, sign and validate the package when there is one.
        `sources` ({"web": path, "package": path}) takes the files from the controller's disk instead of the agent
        workspace: NOVA Game Studio builds a project's branch with no agent task (task id 0, docs/GAME-STUDIO.md)."""
        sources = sources or {}
        if not xf or not xf.get("ran"):
            return None
        b = xf.get("build") or {}
        stages: dict = {}
        now = time.time()
        compiled = bool(b.get("ok")) or b.get("stage") in ("audit", "package")
        delivery = (verdict or {}).get("delivery")
        stages["implementation"] = {"status": "done" if delivery == "verified" else ("failed" if delivery == "failed" else "pending"),
                                    "at": now, "detail": f"NOVA verification: {delivery or 'not judged'}"}
        if b.get("ok") is None:                # Unity browser-only CI run: the package is built on request
            stages["native_build"] = {"status": "pending", "at": now, "detail": b.get("detail") or "not built yet"}
        else:
            stages["native_build"] = {"status": "done" if compiled else "failed", "at": now,
                                      "detail": b.get("compiler", "") if compiled else f"{b.get('stage')}: {b.get('error', '')}"}
        cur = self.db.x("INSERT INTO xbox_builds(task_id,run,created,identity,name,version,stages,facts) VALUES(?,?,?,?,?,?,?,?)",
                        (tid, run, now, str(b.get("identity") or ""), str(b.get("name") or ""), str(b.get("version") or ""),
                         json.dumps(stages), json.dumps({"tests": {k: (xf.get("tests") or {}).get(k) for k in ("ok", "passed", "total")},
                                                         "build": {k: v for k, v in b.items() if k not in ("log",)},
                                                         "project": xf.get("project"), "toolchain": xf.get("toolchain"),
                                                         "ci": {k: (xf.get("ci") or {}).get(k) for k in ("url", "commit", "conclusion", "mode")}
                                                         if xf.get("ci") else None,
                                                         **({"studio": xf["studio"]} if isinstance(xf.get("studio"), dict) else {})})))
        bid = cur.lastrowid
        await self._ingest_web(tid, bid, xf.get("web"), sources.get("web"))
        if not (b.get("ok") and xf.get("package")):
            self._stage(bid, "package_validated", "failed" if compiled else "pending", "no package was produced")
            self._purge(str(b.get("identity") or ""))
            return self.build(bid)
        d = self.root / "builds" / str(bid)
        d.mkdir(parents=True, exist_ok=True)
        unsigned, signed = d / "unsigned.msix", d / f"{b.get('name', 'Game')}_{b.get('version', '0')}_x64.msix"
        try:
            if sources.get("package"):              # Game Studio: the CI package is already on the controller's disk
                src = Path(sources["package"])
                if src.stat().st_size > MAX_PACKAGE:
                    raise XboxError("too_large", "the package is larger than 512 MB")
                shutil.copyfile(src, unsigned)
                h = hashlib.sha256()
                with open(unsigned, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                digest = h.hexdigest()
            else:
                r = await self.agent._runner("GET", f"/tasks/{tid}/xbox-package", timeout=300)
                if len(r.content) > MAX_PACKAGE:
                    raise XboxError("too_large", "the package is larger than 512 MB")
                unsigned.write_bytes(r.content)
                digest = hashlib.sha256(r.content).hexdigest()
                del r                               # do not hold the download while the signer runs
            if b.get("package_sha256") and digest != b["package_sha256"]:
                raise XboxError("mismatch", "the fetched package differs from the one NOVA built")
            res = await self._sign(unsigned, signed)
        except XboxError as e:
            self._stage(bid, "package_validated", "failed", e.message)
            return self.build(bid)
        except Exception as e:  # noqa: BLE001 — recorded on the build, never raised into the agent loop
            self._stage(bid, "package_validated", "failed", f"{e.__class__.__name__}: {str(e)[:300]}")
            return self.build(bid)
        finally:
            unsigned.unlink(missing_ok=True)
        ok = res["ok"] and res["signed"] and res["identity"].get("Publisher") == PUBLISHER
        self.db.x("UPDATE xbox_builds SET package=?, sha256=?, size=? WHERE id=?",
                  (str(signed), _sha256_file(signed), signed.stat().st_size, bid))
        self._stage(bid, "package_validated", "done" if ok else "failed",
                    (f"signed by {res['signer']}; digests verified: {', '.join(res['verified'])}" if ok
                     else "; ".join(res["problems"]) or "signature or publisher check failed"))
        if ok:
            self._stage(bid, "ready", "done", "signed package ready; the console must trust NOVA's certificate once")
        self._purge(str(b.get("identity") or ""))
        return self.build(bid)

    async def _ingest_web(self, tid: int, bid: int, web: Optional[dict], source: Optional[str] = None) -> None:
        """Fetch the browser build (a zip of plain files) and unpack it into builds/<id>/web. Only flat, known file
        types are accepted; anything else refuses the whole build. Recorded in facts.web, never raised."""
        if not web or not web.get("ran"):
            return
        facts = {k: web.get(k) for k in ("ok", "detail", "error", "stage", "engine_version", "version", "source", "files",
                                         "bytes", "seconds", "warnings", "note")}
        if isinstance(web.get("runtime"), dict):     # nova-webcheck (docs/RUNTIME-INTEGRITY.md): browser runtime health
            facts["runtime"] = web["runtime"]
        facts["source"] = {k: (web.get("source") or {}).get(k) for k in ("commit", "dirty")} if isinstance(web.get("source"), dict) else {}
        if web.get("ok"):
            d = self.root / "builds" / str(bid) / "web"
            try:
                if source:                           # Game Studio: the CI zip is on the controller's disk (streamed)
                    if Path(source).stat().st_size > MAX_WEB_ZIP:
                        raise XboxError("too_large", "the browser build is larger than 256 MB")
                    self._unpack_web(Path(source), d)
                else:
                    r = await self.agent._runner("GET", f"/tasks/{tid}/xbox-web", timeout=300)
                    if len(r.content) > MAX_WEB_ZIP:
                        raise XboxError("too_large", "the browser build is larger than 256 MB")
                    self._unpack_web(r.content, d)
                    del r
                facts["unpacked"] = True
            except XboxError as e:
                facts.update(ok=False, error=e.message)
                shutil.rmtree(d, ignore_errors=True)
            except Exception as e:  # noqa: BLE001 — recorded on the build, never raised into the agent loop
                facts.update(ok=False, error=f"{e.__class__.__name__}: {str(e)[:300]}")
                shutil.rmtree(d, ignore_errors=True)
        row = self.db.one("SELECT facts FROM xbox_builds WHERE id=?", (bid,))
        allf = _loads(row["facts"] if row else "{}", {})
        allf["web"] = facts
        self.db.x("UPDATE xbox_builds SET facts=? WHERE id=?", (json.dumps(allf), bid))

    @staticmethod
    def _unpack_web(data, d: Path) -> None:
        """`data`: the zip's bytes, or the path of a zip file (read in chunks, never whole into memory)."""
        shutil.rmtree(d, ignore_errors=True)
        with zipfile.ZipFile(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data) as z:
            members = [m for m in z.infolist() if not m.is_dir()]
            top = [m for m in members if "/" not in m.filename]
            if sum(m.file_size for m in members) > MAX_WEB_FILES or len(top) > 64 or len(members) > MAX_WEB_COUNT:
                raise XboxError("too_large", f"the browser build unpacks to more than 400 MB, 64 top-level files or "
                                             f"{MAX_WEB_COUNT} files")
            for m in members:
                if not web_type(m.filename):
                    raise XboxError("invalid", f"unexpected file in the browser build: {m.filename[:120]!r}")
            if "index.html" not in {m.filename for m in top}:
                raise XboxError("invalid", "the browser build has no index.html")
            d.mkdir(parents=True, exist_ok=True)
            for m in members:
                target = d / m.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)

    def live_link(self, bid: int) -> str:
        if not self.build(bid)["web"]["available"]:
            raise XboxError("no_web", "this build has no browser version (Godot 3.6 and Unity games get one)", 404)
        now = time.time()
        self.live_links = {k: v for k, v in self.live_links.items() if v[1] > now}
        tok = secrets.token_urlsafe(24)
        self.live_links[tok] = (bid, now + LIVE_TTL)
        return tok

    def live_build(self, token: str) -> Optional[int]:
        bid, exp = self.live_links.get(token or "", (None, 0))
        return bid if bid and exp > time.time() else None

    def web_file(self, bid: int, name: str) -> tuple[Path, str]:
        r = self.db.one("SELECT purged FROM xbox_builds WHERE id=?", (bid,))
        ctype = web_type(name)
        p = self.root / "builds" / str(bid) / "web" / name
        if not r or r["purged"] or not ctype or not p.is_file():
            raise XboxError("not_found", "this file of the browser build is not available", 404)
        return p, ctype

    def live(self, bid: int) -> dict:
        """What the Live Game page needs: the build, its browser files, the other playable builds of the same game
        (version switching), and the request to send feedback to (a revision of the same ticket)."""
        b = self.build(bid)
        same = self.db.all("SELECT id FROM xbox_builds WHERE identity=? AND purged=0 ORDER BY id DESC LIMIT 40", (b["identity"],))
        versions = []
        for r in same:
            o = self.build(r["id"])
            if o["web"]["available"]:
                versions.append({"id": o["id"], "task_id": o["task_id"], "version": o["version"], "created": o["created"],
                                 "commit": (o["web"].get("source") or {}).get("commit", ""), "ready": _stage_done(o, "ready")})
        t = self.db.one("SELECT ticket_id FROM ticket_runs WHERE task_id=? ORDER BY id DESC LIMIT 1", (b["task_id"],))
        return {"build": b, "versions": versions, "latest": versions[0]["id"] if versions else None,
                "ticket_id": t["ticket_id"] if t else None,
                "note": "The same game project exported for the browser: it runs on this device's GPU. It is not the "
                        "Xbox build; nothing seen here proves how the game behaves on the console."}

    def _stage(self, bid: int, key: str, status: str, detail: str = "", **extra: Any) -> None:
        row = self.db.one("SELECT stages FROM xbox_builds WHERE id=?", (bid,))
        if not row:
            return
        st = _loads(row["stages"], {})
        st[key] = {"status": status, "at": time.time(), "detail": detail[:600], **extra}
        self.db.x("UPDATE xbox_builds SET stages=? WHERE id=?", (json.dumps(st), bid))

    def _purge(self, identity: str) -> None:
        rows = [r for r in self.db.all("SELECT id, package FROM xbox_builds WHERE identity=? AND purged=0 ORDER BY id DESC",
                                       (identity,))
                if r["package"] or (self.root / "builds" / str(r["id"]) / "web").is_dir()]
        for r in rows[KEEP_BUILDS:]:
            shutil.rmtree(self.root / "builds" / str(r["id"]), ignore_errors=True)
            self.db.x("UPDATE xbox_builds SET purged=1 WHERE id=?", (r["id"],))

    def build(self, bid: int) -> dict:
        r = self.db.one("SELECT * FROM xbox_builds WHERE id=?", (bid,))
        if not r:
            raise XboxError("not_found", "no such Xbox build", 404)
        st = _loads(r.pop("stages"), {})
        r["facts"] = _loads(r["facts"], {})
        r["stages"] = [{"key": k, "label": STAGE_LABELS[k], **(st.get(k) or {"status": "unknown"})} for k in STAGES]
        r["downloadable"] = bool(r["package"]) and not r["purged"] and Path(r["package"]).is_file()
        r["file"] = Path(r.pop("package")).name if r["downloadable"] else ""
        r["jobs"] = [self._job_public(j) for j in self.db.all("SELECT * FROM xbox_jobs WHERE build_id=? ORDER BY id DESC LIMIT 30", (bid,))]
        web = dict(r["facts"].get("web") or {})
        web["available"] = bool(web.get("ok")) and not r["purged"] and (self.root / "builds" / str(bid) / "web" / "index.html").is_file()
        r["web"] = web
        return r

    def builds(self, task_id: Optional[int] = None, limit: int = 30) -> list:
        rows = self.db.all("SELECT id FROM xbox_builds " + ("WHERE task_id=? " if task_id else "") + "ORDER BY id DESC LIMIT ?",
                           ((task_id, limit) if task_id else (limit,)))
        return [self.build(r["id"]) for r in rows]

    def package_path(self, bid: int) -> Path:
        r = self.db.one("SELECT package, purged FROM xbox_builds WHERE id=?", (bid,))
        if not r or not r["package"] or r["purged"] or not Path(r["package"]).is_file():
            raise XboxError("not_found", "the package of this build is not available", 404)
        return Path(r["package"])

    def confirm(self, bid: int, stage: str, ok: bool, note: str = "") -> dict:
        """Owner-only stages: the owner saw the game run on the console (or accepts the build)."""
        if stage not in OWNER_STAGES:
            raise XboxError("invalid", "only hardware_verified and owner_accepted are confirmed by the owner")
        b = self.build(bid)
        launched = next(s for s in b["stages"] if s["key"] == "launched")
        if ok and stage == "hardware_verified" and launched.get("status") != "done":
            raise XboxError("not_launched", "launch the build on the console first, then confirm what you saw", 409)
        self._stage(bid, stage, "done" if ok else "failed", (note or ("confirmed by the owner" if ok else "rejected by the owner"))[:500],
                    by="owner")
        self.db.event("info", "xbox", f"build {bid}: {stage} {'confirmed' if ok else 'rejected'} by the owner")
        return self.build(bid)

    # ── console settings & diagnostics ─────────────────────────────────────────────────────────────────────────────
    def console(self) -> dict:
        c = self.db.kv_get("xbox_console", {}) or {}
        return {"host": c.get("host", ""), "port": int(c.get("port") or 11443), "name": c.get("name", ""),
                "pin_sha256": c.get("pin_sha256", "")}

    def set_console(self, host: str, port: int = 11443, name: str = "", pin: str = "") -> dict:
        host, pin = host.strip(), pin.strip().lower().replace(":", "")
        if not HOST_RE.match(host) or not 1 <= int(port) <= 65535:
            raise XboxError("invalid", "enter the console's local address, e.g. 192.168.1.134, and port 11443")
        if host.count(".") == 3 and not _private_ip(host):
            raise XboxError("invalid", "the console address must be a private (home network) address; the Device "
                            "Portal must never be exposed to the internet")
        if pin and not SHA_RE.match(pin):
            raise XboxError("invalid", "the certificate fingerprint must be 64 hex characters (SHA-256)")
        c = {"host": host, "port": int(port), "name": name.strip()[:40], "pin_sha256": pin}
        self.db.kv_set("xbox_console", c)
        return self.console()

    def status(self) -> dict:
        """What the owner sees: relay, console reachability/mode/auth as last reported, never guessed."""
        relays = [self._relay_public(r) for r in self.db.all("SELECT * FROM xbox_relays WHERE revoked=0 ORDER BY id")]
        online = [r for r in relays if r["online"]]
        diag = (online[0]["info"].get("console") if online else None) or {}
        if not relays:
            state, why = "no_relay", "No home relay is paired yet: NOVA cannot reach the console from the internet by design."
        elif not online:
            state, why = "relay_offline", "The home relay has not reported recently (PC off or relay stopped). Builds are kept."
        elif not diag.get("reachable"):
            state, why = "unreachable", diag.get("detail") or ("The relay cannot reach the console's Device Portal: the console may be "
                                                                 "off, in Retail Mode, or its address changed (DHCP).")
        elif diag.get("auth") == "required":
            state, why = "awaiting_auth", "The Device Portal asks for credentials: enter them on the relay PC (never in NOVA)."
        elif diag.get("pin_ok") is False:
            state, why = "certificate_changed", "The console's Device Portal certificate changed: verify it before continuing."
        elif diag.get("identity_ok") is False:
            state, why = "wrong_device", "The device at this address is not the paired console (address changed?)."
        else:
            state, why = "online", "The console's Device Portal answered through the relay (Developer Mode)."
        trust = None
        if state == "certificate_changed":
            ver = _version(online[0]["info"].get("version"))
            trust = {"fingerprint": str(diag.get("fingerprint") or ""), "possible": False, "reason": ""}
            if ver < TRUST_RELAY_VERSION:
                trust["reason"] = ("the home relay is too old to do this from NOVA: run xbox-relay.ps1 from a new relay kit "
                                   "once on the PC (it keeps the pairing), then approve here")
            elif not trust["fingerprint"]:
                trust["reason"] = "the relay did not report the new certificate yet: run a diagnosis"
            else:
                trust["possible"] = True
        self._expire()
        return {"state": state, "why": why, "console": self.console(), "diagnostics": diag, "relays": relays,
                "certificate_trust": trust,
                "certificate": self.certificate(), "publisher": PUBLISHER,
                "queue": self.db.one("SELECT COUNT(*) n FROM xbox_jobs WHERE status IN ('queued','claimed')")["n"],
                "probe": next((self._job_public(j) for j in self.db.all(
                    "SELECT * FROM xbox_jobs WHERE action='probe' ORDER BY id DESC LIMIT 1")), None)}

    # ── jobs ──────────────────────────────────────────────────────────────────────────────────────────────────────
    def queue(self, bid: Optional[int], action: str) -> dict:
        if action not in ACTIONS:
            raise XboxError("invalid", "unknown action")
        if bid is not None:
            b = self.build(bid)
            ready = next(s for s in b["stages"] if s["key"] == "ready")
            if action == "deploy" and ready.get("status") != "done":
                raise XboxError("not_ready", "this build has no validated, signed package to deploy", 409)
            if action in ("launch", "stop") and next(s for s in b["stages"] if s["key"] == "deployed").get("status") != "done":
                raise XboxError("not_deployed", "deploy this build first", 409)
        if not self.console()["host"]:
            raise XboxError("no_console", "set the console address in Settings → Xbox console first", 409)
        if action == "probe":
            relays = [self._relay_public(r) for r in self.db.all("SELECT * FROM xbox_relays WHERE revoked=0 ORDER BY id")]
            if relays and max(_version((r.get("info") or {}).get("version")) for r in relays) < PROBE_RELAY_VERSION:
                raise XboxError("relay_update", "the home relay is too old for the capability probe: run xbox-relay.ps1 "
                                                "from a new relay kit once on the PC (it keeps the pairing)", 409)
        dup = self.db.one("SELECT id FROM xbox_jobs WHERE status IN ('queued','claimed') AND action=? AND build_id IS ?",
                          (action, bid))
        if dup:
            raise XboxError("busy", "the same action is already waiting for the relay", 409)
        jid = self.db.x("INSERT INTO xbox_jobs(build_id,action,status,created) VALUES(?,?,?,?)",
                        (bid, action, "queued", time.time())).lastrowid
        if bid and action in ("deploy", "launch"):
            self._stage(bid, "deployed" if action == "deploy" else "launched", "pending", f"{action} queued for the home relay")
        return self._job_public(self.db.one("SELECT * FROM xbox_jobs WHERE id=?", (jid,)))

    def trust_console_certificate(self, fingerprint: str) -> dict:
        """The owner approves the console's new Device Portal certificate (it changes when the console restarts into
        Developer Mode). Only the exact fingerprint the relay reported, and the relay checks it again on the console."""
        fp = (fingerprint or "").strip().lower().replace(":", "")
        if not SHA_RE.match(fp):
            raise XboxError("invalid", "the certificate fingerprint must be 64 hex characters (SHA-256)")
        st = self.status()
        trust = st.get("certificate_trust")
        if not trust:
            raise XboxError("not_needed", "the console's certificate has not changed", 409)
        if trust["fingerprint"] != fp:
            raise XboxError("stale", "the relay now reports another certificate: refresh the page and look again", 409)
        if not trust["possible"]:
            raise XboxError("relay_update", trust["reason"], 409)
        if self.db.one("SELECT id FROM xbox_jobs WHERE status IN ('queued','claimed') AND action='trust_certificate'"):
            raise XboxError("busy", "the same action is already waiting for the relay", 409)
        jid = self.db.x("INSERT INTO xbox_jobs(build_id,action,status,created,params) VALUES(NULL,?,?,?,?)",
                        ("trust_certificate", "queued", time.time(), json.dumps({"fingerprint": fp}))).lastrowid
        self.db.event("info", "xbox", f"owner approved the console's new certificate {fp[:12]}…")
        return self._job_public(self.db.one("SELECT * FROM xbox_jobs WHERE id=?", (jid,)))

    def _expire(self) -> None:
        now = time.time()
        for j in self.db.all("SELECT * FROM xbox_jobs WHERE (status='claimed' AND claimed<?) OR (status='queued' AND created<?)",
                             (now - JOB_CLAIM_TTL, now - JOB_QUEUE_TTL)):
            if j["status"] == "claimed" and j["action"].startswith("unity_") and j["claimed"] > now - UNITY_CLAIM_TTL:
                continue
            why = ("the relay took the job but never reported a result" if j["status"] == "claimed"
                   else "no relay picked the job up within 24 hours (PC or relay offline)")
            self.db.x("UPDATE xbox_jobs SET status='expired', finished=?, result=? WHERE id=?",
                      (now, json.dumps({"ok": False, "detail": why + "; not retried automatically"}), j["id"]))
            if j["build_id"] and j["action"] in ("deploy", "launch"):
                self._stage(j["build_id"], "deployed" if j["action"] == "deploy" else "launched", "failed", why)

    def _job_public(self, j: dict) -> dict:
        res = _loads(j.get("result"), {})
        return {"id": j["id"], "build_id": j["build_id"], "action": j["action"], "status": j["status"],
                "created": j["created"], "claimed": j["claimed"], "finished": j["finished"],
                "ok": res.get("ok"), "detail": str(res.get("detail") or "")[:600], "log": str(res.get("log") or "")[-3000:],
                "screenshot": bool(res.get("screenshot")), "probe": res.get("probe"), "unity": res.get("unity"),
                "captures": res.get("captures") or (["game"] if res.get("screenshot") and j["action"].startswith("unity_") else []),
                "video": res.get("video") or None, "live": res.get("live"),
                "shots": res.get("shots") or [], "metrics": res.get("metrics"),
                "params": {k: v for k, v in _loads(j.get("params"), {}).items() if k in ("project_id", "task_id", "sha", "by")}}

    def screenshot(self, jid: int) -> bytes:
        p = self.root / "shots" / f"{int(jid)}.png"
        if not p.is_file():
            raise XboxError("not_found", "no screenshot for this job", 404)
        return p.read_bytes()

    def capture_path(self, jid: int, view: str) -> Path:
        """A Live Director capture (game|scene) of a Unity host job; a job from relay 1.3 only has the Game view."""
        if view not in ("game", "scene"):
            raise XboxError("not_found", "unknown view", 404)
        for name in (f"{int(jid)}-{view}.png",) + ((f"{int(jid)}.png",) if view == "game" else ()):
            p = self.root / "shots" / name
            if p.is_file():
                return p
        raise XboxError("not_found", "no capture of that view for this job", 404)

    def shot_path(self, jid: int, name: str) -> Path:
        """A named capture taken by the game's own playtest (NovaPlaytest.Capture) during an agent playtest."""
        if not SHOT_NAME_RE.match(name or ""):
            raise XboxError("not_found", "unknown capture", 404)
        p = self.root / "shots" / f"{int(jid)}-p-{name}.png"
        if not p.is_file():
            raise XboxError("not_found", "no such capture for this job", 404)
        return p

    def video_path(self, jid: int) -> tuple[Path, str]:
        for mime, ext in VIDEO_MIME.items():
            p = self.root / "videos" / f"{int(jid)}{ext}"
            if p.is_file():
                return p, mime
        raise XboxError("not_found", "no recording for this job", 404)

    def _keep(self, sub: str, n: int) -> None:
        d = self.root / sub
        files = sorted((f for f in d.iterdir() if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True) if d.is_dir() else []
        for f in files[n:]:
            f.unlink(missing_ok=True)

    # ── relay (authenticated by its own token; no cookie, so no CSRF surface) ─────────────────────────────────────
    def pairing_code(self) -> dict:
        code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        self.db.kv_set("xbox_pairing", {"hash": _h(code), "expires": time.time() + PAIRING_TTL})
        return {"code": code, "expires": time.time() + PAIRING_TTL}

    def pair(self, code: str, name: str) -> dict:
        p = self.db.kv_get("xbox_pairing", {}) or {}
        if p and not hmac.compare_digest(p.get("hash", ""), _h(code.strip().upper())):
            p["fails"] = int(p.get("fails") or 0) + 1
            self.db.kv_set("xbox_pairing", p if p["fails"] < 10 else {})    # ten wrong codes burn the code
            p = {}
        if not p or p.get("expires", 0) < time.time():
            raise XboxError("invalid_code", "the pairing code is wrong or expired: create a new one in Settings → Xbox console", 403)
        self.db.kv_set("xbox_pairing", {})      # one use
        token = "nxr_" + secrets.token_urlsafe(32)
        rid = self.db.x("INSERT INTO xbox_relays(name,token_hash,created) VALUES(?,?,?)",
                        (re.sub(r"[^\w .-]", "", name)[:40] or "Home relay", _h(token), time.time())).lastrowid
        self.db.event("info", "xbox", f"home relay {rid} paired")
        return {"token": token, "relay_id": rid, "console": self.console(), "poll_interval": POLL_INTERVAL}

    def relay_auth(self, request: Request) -> dict:
        auth = request.headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        r = self.db.one("SELECT * FROM xbox_relays WHERE token_hash=? AND revoked=0", (_h(token),)) if token else None
        if not r:
            raise XboxError("unauthorized", "unknown or revoked relay", 401)
        return r

    def revoke(self, rid: int) -> None:
        self.db.x("UPDATE xbox_relays SET revoked=1 WHERE id=?", (rid,))
        self.db.x("UPDATE xbox_jobs SET status='queued', claimed=NULL, relay_id=NULL WHERE status='claimed' AND relay_id=?", (rid,))

    def _unity_media(self, jid: int, body: dict, res: dict) -> None:
        """Live Director captures (Game/Scene PNGs) and a short recording (MP4/WebM), checked by their signatures."""
        views = []
        for c in (body.get("captures") or [])[:2] if isinstance(body.get("captures"), list) else []:
            if not isinstance(c, dict) or c.get("view") not in ("game", "scene") or c["view"] in views:
                continue
            try:
                png = base64.b64decode(str(c.get("png") or ""), validate=True)
            except (ValueError, TypeError):
                continue
            if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) <= MAX_SHOT:
                (self.root / "shots").mkdir(parents=True, exist_ok=True)
                (self.root / "shots" / f"{jid}-{c['view']}.png").write_bytes(png)
                views.append(c["view"])
        if views:
            res["captures"] = views
            res["screenshot"] = res.get("screenshot") or "game" in views
        v = body.get("video")
        if isinstance(v, dict) and v.get("mime") in VIDEO_MIME:
            try:
                data = base64.b64decode(str(v.get("data") or ""), validate=True)
            except (ValueError, TypeError):
                data = b""
            sig = data[4:8] == b"ftyp" if v["mime"] == "video/mp4" else data[:4] == b"\x1a\x45\xdf\xa3"
            if data and sig and len(data) <= MAX_VIDEO:
                (self.root / "videos").mkdir(parents=True, exist_ok=True)
                (self.root / "videos" / f"{jid}{VIDEO_MIME[v['mime']]}").write_bytes(data)
                res["video"] = v["mime"]
        self._keep("shots", KEEP_SHOTS)
        self._keep("videos", KEEP_VIDEOS)

    def _relay_public(self, r: dict) -> dict:
        info = _loads(r.get("info"), {})
        return {"id": r["id"], "name": r["name"], "created": r["created"], "last_seen": r["last_seen"],
                "online": bool(r["last_seen"] and time.time() - r["last_seen"] < RELAY_ONLINE_S),
                "info": {k: info.get(k) for k in ("version", "platform", "openappx", "console", "cert_installed", "unity")}}

    def poll(self, relay: dict, body: dict) -> dict:
        info = {k: body.get(k) for k in ("version", "platform", "openappx", "cert_installed")}
        c = body.get("console") if isinstance(body.get("console"), dict) else {}
        info["console"] = {k: c.get(k) for k in ("reachable", "auth", "pin_ok", "identity_ok", "dev_mode", "os_version",
                                                 "device_family", "machine_name", "address", "detail", "checked_at",
                                                 "fingerprint")}
        if not SHA_RE.match(str(info["console"].get("fingerprint") or "")):
            info["console"]["fingerprint"] = None
        info["console"]["detail"] = str(info["console"].get("detail") or "")[:300]
        info["unity"] = _unity_clean(body.get("unity"))
        self.db.x("UPDATE xbox_relays SET last_seen=?, info=? WHERE id=?", (time.time(), json.dumps(info), relay["id"]))
        addr = str(info["console"].get("address") or "")
        if not self.console()["host"] and addr.count(":") == 1:   # paired before the address was saved in NOVA
            host, _, port = addr.partition(":")
            try:
                self.set_console(host, int(port) if port.isdigit() else 11443, name=str(info["console"].get("machine_name") or ""))
                self.db.event("info", "xbox", f"console address {host} taken from the home relay")
            except (XboxError, ValueError):
                pass                                               # not a private address: the owner sets it by hand
        self._expire()
        jobs = []
        for j in self.db.all("SELECT * FROM xbox_jobs WHERE status='queued' ORDER BY id LIMIT 3"):
            if self.db.x("UPDATE xbox_jobs SET status='claimed', claimed=?, relay_id=? WHERE id=? AND status='queued'",
                         (time.time(), relay["id"], j["id"])).rowcount != 1:
                continue
            job = {"id": j["id"], "action": j["action"], "console": self.console()}
            if j["action"].startswith("unity_"):          # Game Studio development host (app/devhost.py)
                job["unity"] = {k: v for k, v in _loads(j.get("params"), {}).items() if k != "project_id"}
                jobs.append(job)
                continue
            if j["action"] == "trust_certificate":
                job["fingerprint"] = _loads(j.get("params"), {}).get("fingerprint", "")
                jobs.append(job)
                continue
            if j["build_id"]:
                b = self.db.one("SELECT * FROM xbox_builds WHERE id=?", (j["build_id"],))
                facts = _loads(b["facts"], {})
                job["build"] = {"id": b["id"], "identity": b["identity"], "version": b["version"], "sha256": b["sha256"],
                                "size": b["size"], "app_id": (facts.get("build") or {}).get("app_id", "Game"),
                                "package_url": f"/autopilot/api/xbox/relay/builds/{b['id']}/package"}
            cert = self.certificate()
            if cert:
                job["certificate"] = {"thumbprint": cert["thumbprint"], "url": "/autopilot/api/xbox/relay/certificate"}
            jobs.append(job)
        # Live Director: answer within seconds while the owner has the panel open or a live change is waiting
        fast = time.time() < self.fast_until or any(j["action"] == "unity_live" for j in jobs)
        return {"jobs": jobs, "poll_interval": 2 if fast else POLL_INTERVAL, "console": self.console()}

    def result(self, relay: dict, jid: int, body: dict) -> dict:
        j = self.db.one("SELECT * FROM xbox_jobs WHERE id=? AND relay_id=? AND status='claimed'", (jid, relay["id"]))
        if not j:
            raise XboxError("not_found", "no such claimed job for this relay", 404)
        ok = body.get("ok") is True
        res = {"ok": ok, "detail": str(body.get("detail") or "")[:1000], "log": _redact(str(body.get("log") or ""))[-6000:],
               "package_full_name": str(body.get("package_full_name") or "")[:200], "running": body.get("running")}
        if j["action"] == "probe" and isinstance(body.get("probe"), dict):
            res["probe"] = _probe_clean(body["probe"])
        if j["action"].startswith("unity_") and isinstance(body.get("unity"), dict):
            res["unity"] = _unity_result_clean(body["unity"])
        if j["action"] == "unity_playtest":
            if isinstance(body.get("metrics"), dict):
                res["metrics"] = _metrics_clean(body["metrics"])
            names = []
            for c in (body.get("shots") or [])[:6] if isinstance(body.get("shots"), list) else []:
                name = str(c.get("name") or "") if isinstance(c, dict) else ""
                if not SHOT_NAME_RE.match(name) or name in names:
                    continue
                try:
                    png = base64.b64decode(str(c.get("png") or ""), validate=True)
                except (ValueError, TypeError):
                    continue
                if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) <= MAX_SHOT:
                    (self.root / "shots").mkdir(parents=True, exist_ok=True)
                    (self.root / "shots" / f"{jid}-p-{name}.png").write_bytes(png)
                    names.append(name)
            res["shots"] = names
        if j["action"] == "unity_live" and isinstance(body.get("live"), list):
            res["live"] = [{"ok": x.get("ok") is True, "error": _redact(str(x.get("error") or ""))[:300],
                            "result": _plain(x.get("result"))} for x in body["live"][:30] if isinstance(x, dict)]
        shot = body.get("screenshot")
        if isinstance(shot, str) and shot:
            try:
                png = base64.b64decode(shot, validate=True)
                if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) <= MAX_SHOT:
                    (self.root / "shots").mkdir(parents=True, exist_ok=True)
                    (self.root / "shots" / f"{jid}.png").write_bytes(png)
                    res["screenshot"] = True
            except (ValueError, TypeError):
                pass
        if j["action"].startswith("unity_"):
            self._unity_media(jid, body, res)
        self.db.x("UPDATE xbox_jobs SET status=?, finished=?, result=? WHERE id=?",
                  ("done" if ok else "failed", time.time(), json.dumps(res), jid))
        bid = j["build_id"]
        if ok and j["action"] == "trust_certificate":
            c = self.db.kv_get("xbox_console", {}) or {}
            if c.get("pin_sha256"):    # NOVA's copy (checked when a relay pairs) follows the console's new certificate
                c["pin_sha256"] = _loads(j.get("params"), {}).get("fingerprint") or c["pin_sha256"]
                self.db.kv_set("xbox_console", c)
        if bid and j["action"] == "deploy":
            self._stage(bid, "deployed", "done" if ok else "failed", res["detail"] or ("installed" if ok else "install failed"),
                        package_full_name=res["package_full_name"])
        elif bid and j["action"] == "launch":
            # launched = Device Portal accepted the start AND the relay saw the process running afterwards
            really = ok and body.get("running") is True
            self._stage(bid, "launched", "done" if really else "failed",
                        res["detail"] or ("started; process seen running" if really else "start failed or the process was not seen running"))
        self.db.event("info" if ok else "warning", "xbox", f"relay job {jid} {j['action']}: {'ok' if ok else 'failed'}",
                      detail=res["detail"][:200])
        return self._job_public(self.db.one("SELECT * FROM xbox_jobs WHERE id=?", (jid,)))


def _unity_clean(u) -> dict:
    """The Unity host's heartbeat: enabled flag, refusal reason, uloop version, per-project presence and Editor state."""
    if not isinstance(u, dict):
        return {"enabled": False}
    projects = {}
    for repo, info in list((u.get("projects") or {}).items())[:20] if isinstance(u.get("projects"), dict) else []:
        if isinstance(info, dict) and re.match(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$", str(repo)):
            projects[str(repo)] = {"present": info.get("present") is True, "library": info.get("library") is True,
                                   "editor": str(info.get("editor") or "")[:30],
                                   "playing": info.get("playing") is True, "link": info.get("link") is True,
                                   "scenes": [s for s in (info.get("scenes") or [])[:20] if isinstance(s, str) and SCENE_RE.match(s)]
                                   if isinstance(info.get("scenes"), list) else []}
    return {"enabled": u.get("enabled") is True, "missing": u.get("missing") is True,
            "refusal": _redact(str(u.get("refusal") or ""))[:300], "uloop": str(u.get("uloop") or "")[:40],
            "root": str(u.get("root") or "")[:60], "projects": projects}


def _plain(v, depth: int = 0):
    """JSON from the game (live values, tunables): plain types only, bounded in size and depth."""
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return _redact(v)[:300]
    if depth >= 6:
        return None
    if isinstance(v, list):
        return [_plain(x, depth + 1) for x in v[:400]]
    if isinstance(v, dict):
        return {str(k)[:80]: _plain(x, depth + 1) for k, x in list(v.items())[:60]}
    return None


def _metrics_clean(m: dict) -> dict:
    """A playtest's metrics (NovaMetrics): {"metrics": {"name.stat": number}} → flat numbers only, bounded."""
    src = m.get("metrics") if isinstance(m.get("metrics"), dict) else m
    out = {}
    for k, v in list(src.items())[:600]:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not METRIC_RE.match(str(k)):
            continue
        if v != v or v in (float("inf"), float("-inf")):
            out[str(k)] = None                    # NaN/inf from the game: kept as a fact (a failed threshold)
        else:
            out[str(k)] = round(float(v), 4)
    return out


def _unity_result_clean(u: dict) -> dict:
    out = {}
    if isinstance(u.get("tests"), dict):
        out["tests"] = {}
        for mode, t in list(u["tests"].items())[:2]:
            if mode not in ("EditMode", "PlayMode") or not isinstance(t, dict):
                continue
            c = {k: t[k] for k in ("TestCount", "PassedCount", "FailedCount", "SkippedCount", "InconclusiveCount")
                 if isinstance(t.get(k), int)}
            c["Status"] = str(t.get("Status") or "")[:30]
            if t.get("Message"):
                c["Message"] = _redact(str(t["Message"]))[:400]
            c["Failed"] = [{"name": str(f.get("name") or "")[:200], "message": _redact(str(f.get("message") or ""))[:500],
                            "file": str(f.get("file") or "")[:200], "line": f.get("line") if isinstance(f.get("line"), int) else None}
                           for f in (t.get("Failed") or [])[:10] if isinstance(f, dict)]
            out["tests"][mode] = c
    for k in ("seconds", "sync_seconds"):
        if isinstance(u.get(k), (int, float)):
            out[k] = float(u[k])
    if u.get("playing") is True:
        out["playing"] = True
    for k in ("cache", "head", "sha"):
        if isinstance(u.get(k), str):
            out[k] = u[k][:60]
    if isinstance(u.get("scene"), str) and SCENE_RE.match(u["scene"]):
        out["scene"] = u["scene"]
    if isinstance(u.get("views"), list):
        out["views"] = [v for v in u["views"][:2] if v in ("game", "scene")]
    for k in ("changed", "protected"):
        if isinstance(u.get(k), list):
            out[k] = [str(x)[:200] for x in u[k][:100]]
    if isinstance(u.get("messages"), list):
        out["messages"] = [{"severity": str(m.get("severity") or "")[:10], "file": str(m.get("file") or "")[:200],
                            "line": m.get("line") if isinstance(m.get("line"), int) else None,
                            "message": _redact(str(m.get("message") or ""))[:300]}
                           for m in u["messages"][:60] if isinstance(m, dict)]
    return out


def _probe_clean(pr: dict) -> dict:
    """Keep only the probe's shape (paths, status, timings, whitelisted facts); never free text beyond short errors."""
    eps = []
    for e in (pr.get("endpoints") or [])[:20]:
        if not isinstance(e, dict):
            continue
        facts = e.get("facts") if isinstance(e.get("facts"), dict) else None
        eps.append({"path": str(e.get("path") or "")[:80], "ok": e.get("ok") is True,
                    "status": e.get("status") if isinstance(e.get("status"), int) else None,
                    "ms": int(e.get("ms") or 0), "bytes": int(e.get("bytes") or 0),
                    "facts": {str(k)[:40]: (v if isinstance(v, (int, float, bool)) or v is None else str(v)[:120])
                              for k, v in list(facts.items())[:10]} if facts else None,
                    "error": _redact(str(e.get("error") or ""))[:160]})
    shots = [{"ms": int(s.get("ms") or 0), "bytes": int(s.get("bytes") or 0)} if "ms" in s else
             {"error": _redact(str(s.get("error") or ""))[:160]} for s in (pr.get("screenshots") or [])[:10] if isinstance(s, dict)]
    fps = pr.get("screenshot_fps")
    return {"endpoints": eps, "screenshots": shots, "screenshot_fps": float(fps) if isinstance(fps, (int, float)) else 0.0}


def _stage_done(b: dict, key: str) -> bool:
    return next((s for s in b["stages"] if s["key"] == key), {}).get("status") == "done"


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _version(v: Any) -> tuple:
    try:
        return tuple(int(x) for x in str(v or "0").split(".")[:3])
    except ValueError:
        return (0,)


def _private_ip(ip: str) -> bool:
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private and not a.is_loopback


SECRET_RE = re.compile(r"(?i)(password|passwd|pwd|authorization|cookie|csrf[-_]?token|token)\s*[:=]\s*\S+")


def _redact(text: str) -> str:
    """Relay logs are shown to the owner: strip anything that looks like a credential."""
    return SECRET_RE.sub(lambda m: m.group(1) + "=[redacted]", text)


# ── HTTP ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class UnityLicenceBody(BaseModel):
    licence: str
    email: str
    password: str


class ConsoleBody(BaseModel):
    host: str
    port: int = 11443
    name: str = ""
    pin_sha256: str = ""


class ActionBody(BaseModel):
    action: str


class TrustBody(BaseModel):
    fingerprint: str


class ConfirmBody(BaseModel):
    stage: str
    ok: bool = True
    note: str = ""


class PairBody(BaseModel):
    code: str
    name: str = "Home relay"


def register(app: FastAPI, ctrl, agent, admin, admin_write) -> Xbox:
    svc = Xbox(ctrl, agent)
    agent.xbox = svc

    def err(e: XboxError) -> JSONResponse:
        return JSONResponse(status_code=e.status, content={"error": e.code, "message": e.message})

    @app.get("/autopilot/api/xbox", dependencies=[Depends(admin)])
    async def xbox_status():
        return {**svc.status(), "builds": svc.builds(limit=15), "stages": STAGE_LABELS}

    @app.get("/autopilot/api/xbox/engines", dependencies=[Depends(admin)])
    async def xbox_engines():
        """Game Engine Registry: engines, versions, capability evidence and live build evidence (app/engines.py)."""
        from . import engines
        return engines.registry(ctrl.db)

    @app.get("/autopilot/api/xbox/gamecraft", dependencies=[Depends(admin)])
    async def xbox_gamecraft():
        """Gameplay catalog and game-development lessons, with the lessons as stored in Knowledge (app/gamecraft.py)."""
        from . import gamecraft
        return gamecraft.catalog(getattr(svc.agent, "knowledge", None))

    @app.get("/autopilot/api/xbox/evaluation/{tid}", dependencies=[Depends(admin)])
    async def xbox_evaluation(tid: int):
        """Transfer-evaluation scorecard for one Xbox game task (app/gamecraft.py evaluate)."""
        from . import gamecraft
        res = gamecraft.evaluate(svc.agent, tid)
        return JSONResponse(res, status_code=404) if res.get("error") else res

    # ── Unity route (app/unity.py, docs/UNITY.md): the owner's Unity licence, write-only ──────────────────────────
    @app.get("/autopilot/api/xbox/unity", dependencies=[Depends(admin)])
    async def xbox_unity():
        return svc.agent.unity.status()

    @app.post("/autopilot/api/xbox/unity", dependencies=[Depends(admin_write)])
    async def xbox_unity_save(body: UnityLicenceBody):
        from .unity import UnityError
        try:
            return svc.agent.unity.save(body.licence, body.email, body.password)
        except UnityError as e:
            return JSONResponse(status_code=e.status, content={"error": e.code, "message": e.message})

    @app.delete("/autopilot/api/xbox/unity", dependencies=[Depends(admin_write)])
    async def xbox_unity_forget():
        return svc.agent.unity.forget()

    @app.post("/autopilot/api/xbox/console", dependencies=[Depends(admin_write)])
    async def xbox_console(body: ConsoleBody):
        try:
            return svc.set_console(body.host, body.port, body.name, body.pin_sha256)
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/certificate", dependencies=[Depends(admin_write)])
    async def xbox_cert_create():
        try:
            return svc.certificate(create=True)
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/certificate.cer", dependencies=[Depends(admin)])
    async def xbox_cert_download():
        p = svc._signing / "nova-xbox.cer"
        if not p.is_file():
            return err(XboxError("not_found", "no certificate yet", 404))
        return FileResponse(p, media_type="application/pkix-cert", filename="nova-xbox.cer")

    @app.get("/autopilot/api/xbox/relay-kit.zip", dependencies=[Depends(admin)])
    async def xbox_relay_kit():
        """The home relay for the owner's PC (script, PowerShell setup, README). No secrets inside."""
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(RELAY_KIT.iterdir()):
                if f.is_file() and f.suffix in (".py", ".ps1", ".txt"):
                    z.write(f, f"nova-xbox-relay/{f.name}")
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"content-disposition": 'attachment; filename="nova-xbox-relay.zip"'})

    @app.post("/autopilot/api/xbox/pairing", dependencies=[Depends(admin_write)])
    async def xbox_pairing():
        return svc.pairing_code()

    @app.delete("/autopilot/api/xbox/relays/{rid}", dependencies=[Depends(admin_write)])
    async def xbox_revoke(rid: int):
        svc.revoke(rid)
        return {"ok": True}

    @app.get("/autopilot/api/xbox/tasks/{tid}", dependencies=[Depends(admin)])
    async def xbox_task(tid: int):
        return {"enabled": svc.task_enabled(tid), "builds": svc.builds(task_id=tid, limit=20), "status": svc.status(),
                "stages": STAGE_LABELS}

    @app.post("/autopilot/api/xbox/tasks/{tid}/build", dependencies=[Depends(admin_write)])
    async def xbox_task_build(tid: int, deploy: bool = False):
        try:
            b = await agent.xbox_build(tid)
            if deploy and b and next(s for s in b["stages"] if s["key"] == "ready").get("status") == "done":
                svc.queue(b["id"], "deploy")
                b = svc.build(b["id"])
            return b or err(XboxError("no_build", "the native build could not run; see the task's activity", 409))
        except XboxError as e:
            return err(e)
        except Exception as e:  # noqa: BLE001 — AgentError (busy, expired workspace) is shown as is
            return JSONResponse(status_code=getattr(e, "status", 409),
                                content={"error": getattr(e, "code", "error"), "message": getattr(e, "message", str(e))})

    @app.get("/autopilot/api/xbox/builds/{bid}", dependencies=[Depends(admin)])
    async def xbox_build(bid: int):
        try:
            return svc.build(bid)
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/builds/{bid}/live", dependencies=[Depends(admin)])
    async def xbox_live(bid: int):
        try:
            return svc.live(bid)
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/builds/{bid}/live-link", dependencies=[Depends(admin_write)])
    async def xbox_live_link(bid: int):
        """A 12-hour sandboxed link to the browser build for the Live Game page's frame."""
        try:
            return {"url": f"/autopilot/live/{svc.live_link(bid)}/index.html", "expires_in": LIVE_TTL}
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/live/{token}/{name:path}")
    async def xbox_live_file(token: str, name: str):
        bid = svc.live_build(token)
        if not bid:
            return JSONResponse({"error": "expired", "message": "This game link has expired. Open Live Game again from NOVA."},
                                status_code=404, headers=LIVE_HEADERS)
        try:
            p, ctype = svc.web_file(bid, name)
        except XboxError as e:
            return JSONResponse({"error": e.code, "message": e.message}, status_code=e.status, headers=LIVE_HEADERS)
        return FileResponse(p, media_type=ctype, headers=LIVE_HEADERS)

    @app.get("/autopilot/api/xbox/builds/{bid}/package", dependencies=[Depends(admin)])
    async def xbox_download(bid: int):
        try:
            p = svc.package_path(bid)
        except XboxError as e:
            return err(e)
        return FileResponse(p, media_type="application/msix", filename=p.name)

    @app.post("/autopilot/api/xbox/builds/{bid}/actions", dependencies=[Depends(admin_write)])
    async def xbox_action(bid: int, body: ActionBody):
        try:
            return svc.queue(bid, body.action)
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/probe", dependencies=[Depends(admin_write)])
    async def xbox_probe():
        """Read-only capability probe of the console through the home relay (docs/LIVE-GAME-STUDIO.md)."""
        try:
            return svc.queue(None, "probe")
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/diagnose", dependencies=[Depends(admin_write)])
    async def xbox_diagnose():
        try:
            return svc.queue(None, "diagnose")
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/console/trust-certificate", dependencies=[Depends(admin_write)])
    async def xbox_trust_certificate(body: TrustBody):
        try:
            return svc.trust_console_certificate(body.fingerprint)
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/builds/{bid}/confirm", dependencies=[Depends(admin_write)])
    async def xbox_confirm(bid: int, body: ConfirmBody):
        try:
            return svc.confirm(bid, body.stage, body.ok, body.note)
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/jobs/{jid}/capture/{view}", dependencies=[Depends(admin)])
    async def job_capture(jid: int, view: str):
        try:
            return FileResponse(svc.capture_path(jid, view), media_type="image/png",
                                headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/jobs/{jid}/shot/{name}", dependencies=[Depends(admin)])
    async def job_shot(jid: int, name: str):
        try:
            return FileResponse(svc.shot_path(jid, name), media_type="image/png",
                                headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/jobs/{jid}/video", dependencies=[Depends(admin)])
    async def job_video(jid: int):
        try:
            p, mime = svc.video_path(jid)
            return FileResponse(p, media_type=mime, headers={"Cache-Control": "private, max-age=86400",
                                                             "X-Content-Type-Options": "nosniff"})
        except XboxError as e:
            return err(e)

    @app.get("/autopilot/api/xbox/jobs/{jid}/screenshot", dependencies=[Depends(admin)])
    async def xbox_shot(jid: int):
        try:
            return Response(svc.screenshot(jid), media_type="image/png")
        except XboxError as e:
            return err(e)

    # relay endpoints: bearer token of a paired relay (pairing itself uses the one-time code)
    @app.post("/autopilot/api/xbox/relay/pair")
    async def relay_pair(body: PairBody):
        try:
            return svc.pair(body.code, body.name)
        except XboxError as e:
            return err(e)

    @app.post("/autopilot/api/xbox/relay/poll")
    async def relay_poll(request: Request):
        try:
            relay = svc.relay_auth(request)
            body = await request.json() if int(request.headers.get("content-length") or 0) <= 64_000 else {}
            reply = svc.poll(relay, body if isinstance(body, dict) else {})
            for hook in svc.poll_hooks:          # Live Director: automatic captures while the PC is on (app/director.py)
                t = asyncio.create_task(hook())
                svc._hook_tasks.add(t)
                t.add_done_callback(svc._hook_tasks.discard)
            return reply
        except XboxError as e:
            return err(e)
        except ValueError:
            return err(XboxError("invalid", "body must be JSON"))

    @app.get("/autopilot/api/xbox/relay/builds/{bid}/package")
    async def relay_package(bid: int, request: Request):
        try:
            relay = svc.relay_auth(request)
            if not ctrl.db.one("SELECT id FROM xbox_jobs WHERE build_id=? AND relay_id=? AND status='claimed'", (bid, relay["id"])):
                raise XboxError("forbidden", "this relay has no claimed job for that build", 403)
            p = svc.package_path(bid)
        except XboxError as e:
            return err(e)
        return FileResponse(p, media_type="application/msix", filename=p.name)

    @app.get("/autopilot/api/xbox/relay/certificate")
    async def relay_cert(request: Request):
        try:
            svc.relay_auth(request)
        except XboxError as e:
            return err(e)
        p = svc._signing / "nova-xbox.cer"
        return FileResponse(p, media_type="application/pkix-cert", filename="nova-xbox.cer") if p.is_file() \
            else err(XboxError("not_found", "no certificate yet", 404))

    @app.post("/autopilot/api/xbox/relay/jobs/{jid}/result")
    async def relay_result(jid: int, request: Request):
        try:
            relay = svc.relay_auth(request)
            if int(request.headers.get("content-length") or 0) > 24 * 1024 * 1024:   # a Director recording: 10 MB base64
                raise XboxError("too_large", "result too large")
            body = await request.json()
            return svc.result(relay, jid, body if isinstance(body, dict) else {})
        except XboxError as e:
            return err(e)
        except ValueError:
            return err(XboxError("invalid", "body must be JSON"))

    return svc
