"""Live Game Studio (docs/LIVE-GAME-STUDIO.md): the real game, exported by Godot 3.6's official web template from the
same project, played in a sandboxed frame with a virtual controller, capture and evidence.

Controller tests need nothing installed. The real-engine test exports tests/fixtures/live-pad with `nova-xbox web`
and drives it in headless Chromium: what Godot reads from the controller (sticks, analog triggers, every button,
simultaneous presses, release on tab switch), the 30-second clip (video + game audio), the screenshot, the evidence,
and the isolation of the frame. It is skipped without Godot 3.6 + web template + a browser (CI has all three)."""
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

from test_agent import ADMIN, WRITE, agents  # noqa: F401  (agents is a fixture)

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / "agent" / "xbox" / "engines" / "godot3" / "live"
FIXTURE = Path(__file__).parent / "fixtures" / "live-pad"
TOOL = ROOT / "agent" / "nova-xbox"


# ── the bridge files ───────────────────────────────────────────────────────────────────────────────────────────────
def test_bridge_is_bounded_message_only_and_never_stores():
    js = (LIVE / "nova-live.js").read_text()
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.S)
    for banned in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "fetch(", "XMLHttpRequest", "WebSocket"):
        assert banned not in code, banned
    # bounded buffers: states, logs, input history, clip length and bytes
    for bound in ("KEEP_STATES = 120", "KEEP_LOGS = 300", "KEEP_INPUT_MS = 60000", "BUFFER_MS = 30000", "BUFFER_MAX_BYTES = 40 * 1024 * 1024"):
        assert bound in js
    # commands come only from the embedding page, from a fixed list
    assert "e.source !== window.parent" in code and "COMMANDS.indexOf(m.cmd) < 0" in code
    # releasing on blur / hidden tab, so no button stays held
    assert 'addEventListener("visibilitychange"' in code and 'addEventListener("blur"' in code
    gd = (LIVE / "nova_live.gd").read_text()
    assert "lefttrigger:a6,righttrigger:a7" in gd and 'OS.has_feature("JavaScript")' in gd
    assert "Input.add_joy_mapping(STANDARD_FIX, true)" in gd


def test_web_template_is_pinned_and_fetched_with_the_engine():
    spec = json.loads((ROOT / "agent/xbox/engines/godot3/engine.json").read_text())
    web = spec["downloads"]["templates"]["web_members"]
    assert re.fullmatch(r"[0-9a-f]{64}", web["templates/webassembly_release.zip"])
    assert 'tp.get("web_members")' in (ROOT / "agent/xbox/engines/godot3/fetch.py").read_text()
    assert "def godot_web" in TOOL.read_text() and "web_build(t, call, proj, outdir)" in (ROOT / "agent/runner.py").read_text()


# ── controller: store, serve sandboxed, expire, refuse unsafe zips ────────────────────────────────────────────────
def web_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


GOOD = {"index.html": b"<html><head><script src=\"nova-live.js\"></script></head><body><canvas></canvas></body></html>",
        "index.js": b"var Engine;", "index.wasm": b"\x00asm\x01\x00\x00\x00", "index.pck": b"GDPC", "nova-live.js": b"(function(){})();"}


def xf_web(ok=True, build_ok=False):
    return {"ran": True, "project": ".", "tests": {"ok": True, "passed": 3, "total": 3},
            "build": {"ok": build_ok, "stage": "compile" if not build_ok else "packaged", "identity": "Nova.LivePad",
                      "name": "LivePad", "version": "1.0.0.1", "error": "" if build_ok else "not needed here"},
            "web": {"ok": ok, "ran": True, "engine_version": "3.6.stable.official.de2f0f147", "version": "1.0.0",
                    "source": {"commit": "a" * 40, "dirty": False}, "files": {k: len(v) for k, v in GOOD.items()},
                    "bytes": 100, "seconds": 2.0, "note": "browser build", "error": "" if ok else "export failed"}}


async def test_web_build_is_stored_served_sandboxed_and_expires(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    svc = mgr.xbox
    runner.xbox_web = web_zip(GOOD)
    b = await svc.ingest(7, 1, xf_web())
    assert b["web"]["available"] and b["web"]["source"]["commit"] == "a" * 40
    # the package failed but the browser build is still playable; stages stay as they were (nothing about the console)
    st = {s["key"]: s["status"] for s in b["stages"]}
    assert st["native_build"] == "failed" and st["launched"] == "unknown" and st["hardware_verified"] == "unknown"
    live = (await admin.get(f"/autopilot/api/xbox/builds/{b['id']}/live", headers=ADMIN)).json()
    assert live["latest"] == b["id"] and [v["id"] for v in live["versions"]] == [b["id"]] and "not the Xbox build" in live["note"]
    # only a logged-in owner mints a link
    assert (await admin.post(f"/autopilot/api/xbox/builds/{b['id']}/live-link")).status_code in (401, 403)
    link = (await admin.post(f"/autopilot/api/xbox/builds/{b['id']}/live-link", headers=WRITE)).json()
    assert re.fullmatch(r"/autopilot/live/[A-Za-z0-9_-]{20,}/index.html", link["url"])
    r = await admin.get(link["url"])
    assert r.status_code == 200 and r.content == GOOD["index.html"]
    csp = r.headers["content-security-policy"]
    assert csp.startswith("sandbox allow-scripts") and "allow-same-origin" not in csp and "allow-top-navigation" not in csp
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"
    wasm = await admin.get(link["url"].replace("index.html", "index.wasm"))
    assert wasm.status_code == 200 and wasm.headers["content-type"] == "application/wasm"
    for bad in ("..%2Fsecrets.json", "missing.js", "nova.exe", ".hidden.js"):
        assert (await admin.get(link["url"].replace("index.html", bad))).status_code == 404
    # a second build of the same game appears as a newer version
    b2 = await svc.ingest(8, 1, xf_web())
    live = (await admin.get(f"/autopilot/api/xbox/builds/{b['id']}/live", headers=ADMIN)).json()
    assert live["latest"] == b2["id"] and [v["id"] for v in live["versions"]] == [b2["id"], b["id"]]
    # links expire
    tok = link["url"].split("/")[3]
    svc.live_links[tok] = (b["id"], time.time() - 1)
    assert (await admin.get(link["url"])).status_code == 404
    # a build without a browser version gets no link
    b3 = await svc.ingest(9, 1, xf_web(ok=False))
    assert not b3["web"]["available"] and b3["web"]["error"] == "export failed"
    assert (await admin.post(f"/autopilot/api/xbox/builds/{b3['id']}/live-link", headers=WRITE)).status_code == 404


async def test_feedback_goes_to_the_same_request_as_a_revision(agents):
    """The Live page sends feedback with POST /tickets/{id}/revise; the live endpoint names that ticket."""
    ctrl, router, mgr, runner, gh, admin = agents()
    svc = mgr.xbox
    runner.xbox_web = web_zip(GOOD)
    ctrl.db.x("INSERT INTO ticket_runs(ticket_id,task_id,revision,mode,created) VALUES(?,?,?,?,?)", (42, 11, 0, "start", time.time()))
    b = await svc.ingest(11, 1, xf_web())
    live = (await admin.get(f"/autopilot/api/xbox/builds/{b['id']}/live", headers=ADMIN)).json()
    assert live["ticket_id"] == 42 and live["build"]["task_id"] == 11


@pytest.mark.parametrize("files, why", [
    ({**GOOD, "../escape.html": b"x"}, "unexpected file"),
    ({**GOOD, "assets/a.js": b"x"}, "unexpected file"),
    ({**GOOD, "tool.exe": b"MZ"}, "unexpected file"),
    ({**GOOD, "StreamingAssets/../x.json": b"x"}, "unexpected file"),
    ({**GOOD, "StreamingAssets/aa/.hidden.json": b"x"}, "unexpected file"),
    ({**GOOD, "StreamingAssets/aa/run.exe": b"MZ"}, "unexpected file"),
    ({**GOOD, "StreamingAssets/" + "/".join("d" * 9) + "/x.json": b"x"}, "unexpected file"),
    ({**GOOD, "Other/aa/x.json": b"x"}, "unexpected file"),
    ({k: v for k, v in GOOD.items() if k != "index.html"}, "no index.html"),
])
async def test_unsafe_browser_builds_are_refused_whole(agents, files, why):
    ctrl, router, mgr, runner, gh, admin = agents()
    svc = mgr.xbox
    runner.xbox_web = web_zip(files)
    b = await svc.ingest(5, 1, xf_web())
    assert not b["web"]["available"] and why in b["web"]["error"]
    assert not (svc.root / "builds" / str(b["id"]) / "web").exists()


async def test_unity_streaming_assets_are_served_with_safe_paths(agents):
    """Imported Unity projects load Addressables from StreamingAssets/ (docs/GAME-STUDIO.md): the one subfolder a
    browser build may have, served under the same sandboxed link with safe segments and known types only."""
    ctrl, router, mgr, runner, gh, admin = agents()
    svc = mgr.xbox
    files = {**GOOD, "StreamingAssets/aa/catalog.bin": b"CAT", "StreamingAssets/aa/settings.json": b"{}",
             "StreamingAssets/aa/catalog.hash": b"abc", "StreamingAssets/aa/WebGL/defaultlocalgroup_all_1f2e.bundle": b"UnityFS"}
    runner.xbox_web = web_zip(files)
    b = await svc.ingest(7, 1, xf_web())
    assert b["web"]["available"], b["web"]
    link = (await admin.post(f"/autopilot/api/xbox/builds/{b['id']}/live-link", headers=WRITE)).json()["url"]
    r = await admin.get(link.replace("index.html", "StreamingAssets/aa/WebGL/defaultlocalgroup_all_1f2e.bundle"))
    assert r.status_code == 200 and r.content == b"UnityFS" and r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert (await admin.get(link.replace("index.html", "StreamingAssets/aa/catalog.hash"))).content == b"abc"
    for bad in ("StreamingAssets/%2E%2E/index.html", "StreamingAssets/aa/%2E%2E/settings.json", "StreamingAssets%2F..%2F..%2Fx.json", "StreamingAssets/aa/nope.json",
                "Build/index.wasm", "StreamingAssets//aa/settings.json"):
        assert (await admin.get(link.replace("index.html", bad))).status_code == 404, bad


# ── the real engine in a real browser ──────────────────────────────────────────────────────────────────────────────
def _godot_home() -> Path:
    return Path(os.environ.get("NOVA_GODOT_HOME", "/opt/godot"))


def _engine_ready() -> bool:
    return (_godot_home() / "godot").exists() and (_godot_home() / "templates" / "webassembly_release.zip").exists()


def _browser_ready() -> bool:
    if not shutil.which("node"):
        return False
    probe = "try{require('playwright-core')}catch(e){require('playwright')}"
    env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    return subprocess.run(["node", "-e", probe], env=env, capture_output=True).returncode == 0


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PARENT = """<!doctype html><html><body style="margin:0">
<iframe id="g" src="%s" sandbox="allow-scripts allow-pointer-lock" allow="gamepad *; autoplay *" style="width:960px;height:540px;border:0"></iframe>
<script>
const f = document.getElementById('g'); let seq = 0; const wait = {}; window.states = [];
window.addEventListener('message', e => { if (e.source !== f.contentWindow) return; const m = e.data; if (!m || m.nova !== 'live') return;
  if (m.event === 'state') { window.states.push(m.state); window.last = m.state; return; }
  const w = wait[m.id]; if (w) { delete wait[m.id]; m.ok ? w[0](m.result) : w[1](new Error(m.error)); } });
window.live = (cmd, ...args) => new Promise((res, rej) => { const id = ++seq; wait[id] = [res, rej]; f.contentWindow.postMessage({ nova: 'live', id, cmd, args }, '*'); });
</script></body></html>"""


@pytest.mark.skipif(not _engine_ready() and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
                    reason="Godot 3.6 + web template not installed (CI installs them with engines/godot3/fetch.py)")
async def test_real_engine_reads_the_virtual_controller_and_captures_in_a_sandbox(agents, tmp_path):
    if not _browser_ready():
        pytest.skip("no headless browser with playwright in this environment")
    out = tmp_path / "web"
    p = subprocess.run([sys.executable, str(TOOL), "--json", "web", str(FIXTURE), "--out", str(out)],
                       capture_output=True, text=True, timeout=900)
    facts = json.loads(p.stdout[p.stdout.index("{"):])
    assert facts["ok"], facts
    assert {"index.html", "index.js", "index.wasm", "index.pck", "nova-live.js"} <= set(facts["files"])
    assert facts["engine_version"].startswith("3.6.stable") and "not the Xbox build" in facts["note"]

    ctrl, router, mgr, runner, gh, admin = agents()
    svc = mgr.xbox
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):
            if f.is_file() and f.suffix in (".html", ".js", ".wasm", ".pck", ".png", ".json"):
                z.write(f, f.name)
    runner.xbox_web = buf.getvalue()
    xf = xf_web()
    xf["web"].update({k: facts[k] for k in ("engine_version", "version", "source", "files", "bytes", "seconds", "note")})
    b = await svc.ingest(3, 1, xf)
    assert b["web"]["available"], b["web"]
    tok = svc.live_link(b["id"])

    # The real controller app on a real port (the browser needs HTTP), and the embedding page on another origin.
    import uvicorn
    app_port, page_port = _free_port(), _free_port()
    server = uvicorn.Server(uvicorn.Config(admin._transport.app, host="127.0.0.1", port=app_port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    page = PARENT % f"http://127.0.0.1:{app_port}/autopilot/live/{tok}/index.html"

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page.encode())

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", page_port), Page)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        env = dict(os.environ, NODE_PATH=subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
        import asyncio
        proc = await asyncio.create_subprocess_exec("node", str(Path(__file__).parent / "live_check.cjs"),
                                                    f"http://127.0.0.1:{page_port}/", str(tmp_path),
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
        so, se = await asyncio.wait_for(proc.communicate(), timeout=600)
    finally:
        httpd.shutdown()
        server.should_exit = True
    res = json.loads(so.decode() or "{}")
    assert res.get("ok"), (res, se.decode()[-2000:])
    s = res["steps"]
    # Godot sees one standard gamepad, at rest
    assert s["connected"]["pads"] == 1 and s["connected"]["down"] == [] and all(v == 0 for v in s["connected"]["axes"].values())
    # sticks, analog triggers and buttons at the same time (multitouch on the page = simultaneous inputs here)
    held = s["held"]
    assert held["axes"] == {"lx": 0.5, "ly": -1, "rx": -0.25, "ry": 0.75, "lt": 0.4, "rt": 1}
    assert {"A", "LB", "Up", "Menu", "LS"} <= set(held["down"])
    # partial trigger pulls are read exactly, and releasing returns to 0 (Godot 3.6's web trigger mapping is fixed)
    assert s["partial"]["axes"]["lt"] == 0.1 and s["partial"]["axes"]["rt"] == 0.6
    assert s["released"]["axes"]["lt"] == 0 and s["released"]["axes"]["rt"] == 0 and s["released"]["down"] == []
    assert set(s["others"]["down"]) == {"B", "X", "Y", "RB", "RS", "View", "Down", "Left", "Right"}
    # hiding the tab releases everything; disconnecting leaves nothing held
    assert s["after_hidden"]["down"] == [] and s["after_hidden"]["axes"]["lx"] == 0 and s["after_hidden"]["axes"]["rt"] == 0
    assert s["off"]["pads"] == 0 and s["off"]["down"] == []
    assert sum(s["off"]["presses"].values()) >= 14   # every button press was seen by the engine
    # capture
    assert res["buffer_started"] is True and res["shot_type"] == "image/png" and res["clip_type"].startswith("video/webm")
    assert (tmp_path / "shot.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    if shutil.which("ffprobe"):
        pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(tmp_path / "clip.webm")],
                            capture_output=True, text=True)
        kinds = sorted(st["codec_type"] for st in json.loads(pr.stdout)["streams"])
        assert kinds == ["audio", "video"], pr.stdout
    assert res["evidence"]["states"] >= 3 and res["evidence"]["inputs"] >= 3 and res["evidence"]["has_last"]
    # isolation: opaque origin, no access to the embedding page or to storage
    assert res["frame_origin"] == "null" and res["frame_reads_parent"] is False and res["frame_storage"] == "blocked"
