"""Staging preview of the VELLUR dashboard, used when VELLUR (or anyone) works on VELLUR itself.

It starts the real controller app from THIS checkout with an empty demo database in a temporary folder, no provider
keys, no GPU, an in-memory simulated agent runner and dry-run mode, and lets the previewed page act as a signed-in owner so every screen
can be looked at. It never touches the production data or the production process, and install.sh does not copy this
file to the server.

    PORT=4173 bash dev/preview.sh
"""
import asyncio
import base64
import hashlib
import json
import os
import secrets
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "autopilot"))
SECRET = secrets.token_hex(24)
os.environ.update(AUTOPILOT_DATA_DIR=tempfile.mkdtemp(prefix="vellur-preview-"), AUTOPILOT_ADMIN_SECRET=SECRET,
                  AUTOPILOT_LIVE="0", AGENT_RUNNER_URL="", AGENT_RUNNER_SECRET="", VAST_API_KEY="", LITELLM_MASTER_KEY="")

import uvicorn  # noqa: E402

from demo_runner import DemoRunner
from dataclasses import replace

from app.agent import AgentManager  # noqa: E402
from app.api import build_admin  # noqa: E402
from app.auth import Auth  # noqa: E402
from app.images import ImageResult  # noqa: E402
from app.main import build  # noqa: E402
from app.model_intel import infer_capabilities, labels  # noqa: E402
from app.router import Router  # noqa: E402


def seed(db) -> tuple[int, int]:
    """A little demo content so the screens are not empty."""
    now = time.time()
    cur = db.x("INSERT INTO conversations(title,model,created,updated) VALUES(?,?,?,?)", ("Demo conversation", "vellur-chat", now, now))
    cid = cur.lastrowid
    for role, text in (("user", "What can you do?"), ("assistant", "This is the **staging preview** of NOVA. "
                                                           "Nothing here is connected to real models or data.")):
        db.x("INSERT INTO messages(conv_id,role,content,created) VALUES(?,?,?,?)", (cid, role, text, now))
    cur = db.x("INSERT INTO tasks(created,updated,state,repo,base,model,prompt,outcome,runs,files_changed,started,ended) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (now, now, "done", "demo/project", "main", "vellur-coder",
                                                   "Demo task: restyle the landing page", "completed", 1, 1, now, now))
    tid = cur.lastrowid
    report = {"run": 1, "outcome": "completed", "why": "Demo report shown in the staging preview.", "sections": {}, "tests":
              [{"command": "npm test", "exit": 0, "status": "completed", "test": True}], "files":
              [{"path": "index.html", "status": "M", "added": 12, "removed": 3}], "shots": [], "errors": [],
              "cost_run_usd": 0.0, "cost_total_usd": 0.0, "tokens": {"input": 1200, "output": 340}, "tool_calls": 4}
    events = [("user", {"text": "Demo task: restyle the landing page"}), ("status", {"text": "Agent started", "state": "running"}),
              ("text", {"text": "I'll look at the current page first."}),
              ("tool", {"tool": "read", "status": "completed", "input": {"filePath": "index.html"}, "output": "", "title": "index.html"}),
              ("tool", {"tool": "edit", "status": "completed", "input": {"filePath": "index.html", "oldString": "<h1>Old</h1>",
                                                                          "newString": "<h1>New</h1>"}, "output": ""}),
              ("tool", {"tool": "bash", "status": "completed", "input": {"command": "npm test", "description": "Run the tests"},
                        "output": "12 passed", "exit": 0}),
              ("text", {"text": "## Summary\nThe page is restyled.\n## Done\n- New heading\n## Not done\nnothing\nSTATUS: COMPLETE"}),
              ("report", report)]
    for kind, data in events:
        db.x("INSERT INTO task_events(task_id,ts,run,kind,data) VALUES(?,?,?,?,?)", (tid, now, 1, kind, json.dumps(data)))
    db.x("UPDATE tasks SET report=? WHERE id=?", (json.dumps(report), tid))
    db.kv_set(f"conversation_task_{cid}", tid)
    from app.knowledge import Knowledge
    k = Knowledge(db)
    k.create({"project": "demo/project", "namespace": "Decisions", "status": "decided", "title": "Landing page keeps one call to action",
              "body": "Demo record: the owner decided the landing page has exactly one primary button."}, source="owner (demo)")
    k.create({"namespace": "Constraints", "title": "No localStorage in dashboards",
              "body": "Demo record: dashboards keep state on the server or in cookies, never in localStorage."}, source="owner (demo)")
    k.record_run({"id": tid, "repo": "demo/project", "prompt": "Demo task: restyle the landing page"}, 1, report)

    # 3D Studio scenes
    for i, (title, desc) in enumerate((
        ("Robot arm", "6-DOF articulated arm with IK targets, ready for animation"),
        ("Scene layout", "Modular room with procedural furniture placement"),
        ("Character base", "Low-poly character with rigging helpers"),
    ), 1):
        db.x("INSERT INTO studio_scenes(title,description,version,task_id,created,updated) VALUES(?,?,?,?,?,?)",
             (title, desc, "1.0", tid, now - i * 3600, now - i * 3600))

    # Self-dev runs
    for i, (title, goal, stage) in enumerate((
        ("Add dark mode", "Implement dark/light theme toggle with persistence", "TEST"),
        ("Refactor API routes", "Split monolithic router into feature modules", "REVIEW"),
        ("Update dependencies", "Bump all deps to latest compatible versions", "COMPLETED"),
    ), 1):
        db.x("INSERT INTO selfdev_runs(title,goal,stage,target_paths,agent_task_id,created,updated) VALUES(?,?,?,?,?,?,?)",
             (title, goal, stage, json.dumps(["autopilot/app/api.py", "autopilot/app/router.py"]), tid + i, now - i * 7200, now - i * 7200))


    # Events for live activity feed
    for kind, data in (
        ("info", {"text": "GPU session started on HyperAI H100"}),
        ("info", {"text": "Agent task completed: Add dark mode"}),
        ("info", {"text": "3D scene saved: Robot arm v1.2"}),
        ("info", {"text": "Self-dev run finished: Update dependencies"}),
    ):
        db.event(kind, "mission", data["text"])

    return cid, tid


def demo_png(prompt: str, width: int = 512, height: int = 512) -> bytes:
    """A real PNG made locally, so the preview never needs an image API."""
    digest = hashlib.sha256(str(prompt or "preview").encode()).digest()
    r0, g0, b0, r1, g1, b1 = digest[:6]
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            mix = (x / max(1, width - 1) + y / max(1, height - 1)) / 2
            r, g, b = int(r0 + (r1 - r0) * mix), int(g0 + (g1 - g0) * mix), int(b0 + (b1 - b0) * mix)
            if ((x // 48) + (y // 48)) % 2:
                r, g, b = int(r * 0.78), int(g * 0.78), int(b * 0.78)
            if x < 6 or y < 6 or x >= width - 6 or y >= height - 6:
                r = g = b = 245
            row += bytes((r, g, b))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


class DemoUpstream:
    """OpenAI-shaped fake provider used only by the preview: no network, no keys, no cost."""

    def __init__(self):
        self.calls = []

    def handler(self, req: httpx.Request):
        body = json.loads(req.content or b"{}") if req.method == "POST" else {}
        self.calls.append((req.url.path, body))
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": "demo-chat", "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                 "supported_parameters": ["tools", "reasoning"], "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "demo-image", "architecture": {"input_modalities": ["text"], "output_modalities": ["image", "text"]},
                 "pricing": {"prompt": "0", "completion": "0"}}]})
        if req.url.path.endswith("/images/generations"):
            prompt = str(body.get("prompt") or "preview image")
            return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(demo_png(prompt)).decode()}],
                                             "usage": {"cost": 0.02}})
        if req.url.path.endswith("/chat/completions"):
            messages = body.get("messages") or []
            prompt = " ".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
            if body.get("model") == "demo-image" or set(body.get("modalities") or []) & {"image", "image_url"}:
                url = "data:image/png;base64," + base64.b64encode(demo_png(prompt)).decode()
                return httpx.Response(200, json={"choices": [{"message": {"content": "Preview image",
                                                                         "images": [{"image_url": {"url": url}}]}}],
                                                 "usage": {"cost": 0.02}})
            answer = ("This is the **staging preview** answer. The demo provider is local: no API key, no real model "
                      "and no cost. Configure a real provider in Models to use NOVA for real work.")
            if body.get("stream"):
                chunks = [{"choices": [{"delta": {"content": answer}}]},
                          {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 28}}]
                text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
                return httpx.Response(200, content=text.encode(), headers={"content-type": "text/event-stream"})
            return httpx.Response(200, json={"choices": [{"message": {"content": answer}}],
                                             "usage": {"prompt_tokens": 12, "completion_tokens": 28}})
        return httpx.Response(404, json={"error": {"message": "unknown preview endpoint"}})


def configure_demo(ctrl, router: Router) -> None:
    router.update_provider("preview", {"display": "Preview demo (no API)", "base_url": "https://preview.invalid/v1",
                                       "plan": "per_token", "api_key": "preview-demo-key"})
    rows, meta = [], {}
    for mid, image, ctx in (("demo-chat", False, 32000), ("demo-image", True, 0)):
        raw = {"architecture": {"input_modalities": ["text"],
                                "output_modalities": ["image", "text"] if image else ["text"]},
               "supported_parameters": ["tools", "reasoning"] if not image else []}
        caps = infer_capabilities(mid, raw, "preview")
        rows.append({"id": mid, "in": 0.0, "out": 0.0, "ctx": ctx})
        meta[mid] = {"capabilities": caps, "labels": labels(caps), "image_price": 0.02 if image else None,
                     "input": 0.0, "output": 0.0, "context": ctx}
    router.db.kv_set("llm_catalog_preview", {"ts": time.time(), "models": rows})
    router.db.kv_set("llm_catalog_meta_preview", {"ts": time.time(), "models": meta})
    ctrl.settings.update({"routes": {"vellur-coder": ["preview:demo-chat"], "vellur-chat": ["preview:demo-chat"],
                                     "vellur-max": ["preview:demo-chat"], "vellur-image": ["preview:demo-image"]},
                          "prices": {"preview:demo-chat": [0, 0]},
                          "image_prices": {"preview:demo-image": 0.02},
                          "image_confirm_paid": True, "agent_image_generation": True, "agent_auto_publish": False,
                          "auto_allowance_usd": 1.0})


def seed_demo_image(app, db, cid: int, tid: int) -> None:
    store = app.state.images.store
    row = store.save(ImageResult(demo_png("Demo generated image"), "image/png", 512, 512),
                     "Demo generated image", "preview:demo-image", "preview", "demo-image", 0.0, "plan",
                     conv_id=cid, task_id=tid)
    db.x("INSERT INTO messages(conv_id,role,content,created,meta) VALUES(?,?,?,?,?)",
         (cid, "assistant", "Generated image (preview demo, no real provider)", time.time(),
          json.dumps({"images": [store.public(row)], "model": "vellur-image", "target": "preview:demo-image",
                      "cost_usd": 0.0, "cost_source": "plan"})))
    db.x("UPDATE conversations SET updated=? WHERE id=?", (time.time(), cid))


class AsOwner:
    """Lets the previewed page act as the signed-in owner of this throwaway instance (it has no real data or keys)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path == "/":
            await send({"type": "http.response.start", "status": 302, "headers": [(b"location", b"/autopilot/")]})
            return await send({"type": "http.response.body", "body": b""})
        if path == "/autopilot/api/auth/me":
            body = json.dumps({"logged_in": True, "must_change": False, "password_set": True, "preview": True}).encode()
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
            return await send({"type": "http.response.body", "body": body})
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"origin", b"x-vellur-admin", b"cookie")]
        headers.append((b"x-vellur-admin", SECRET.encode()))
        async def marked_send(message):
            if path == "/autopilot/":
                if message["type"] == "http.response.start":
                    message = dict(message, headers=[(k, v) for k, v in message.get("headers", []) if k != b"content-length"])
                elif message["type"] == "http.response.body":
                    badge = b'<div style="position:fixed;bottom:3px;right:8px;z-index:100;pointer-events:none;font:9px monospace;color:var(--muted);background:var(--bg);padding:3px 6px;border-radius:3px">DEMO / SIMULATED SERVICES</div>'
                    message = dict(message, body=message.get("body", b"").replace(b"</body>", badge + b"</body>"))
            await send(message)
        await self.app(dict(scope, headers=headers), receive, marked_send)


def demo_github(req: httpx.Request) -> httpx.Response:
    """The preview has no GitHub token; answer the read-only repo/branch lookups its demo project needs."""
    path = req.url.path.rstrip("/")
    if path == "/repos/demo/project/branches":
        return httpx.Response(200, json=[{"name": "main"}, {"name": "nova/demo-preview"}])
    if path == "/repos/demo/project":
        return httpx.Response(200, json={"full_name": "demo/project", "default_branch": "main", "private": True,
                                         "permissions": {"pull": True, "push": True, "admin": False, "maintain": True}})
    return httpx.Response(403)


def seed_demo_xbox(db, data_dir: str) -> None:
    """A demo native Xbox request with one build, so the Xbox card and console page can be looked at (simulated data:
    no console, no relay, no package file)."""
    now = time.time()
    tid = db.x("INSERT INTO tasks(created,updated,state,repo,base,model,prompt,outcome,runs,files_changed,started,ended) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (now, now, "done", "demo/first-contact", "main", "vellur-coder",
                                                   "Demo: NOVA — FIRST CONTACT, a native Xbox game", "completed", 1, 3, now, now)).lastrowid
    db.kv_set(f"task_workflow_{tid}", {"class": "xbox_game", "title": "Native Xbox game", "reason": "keyword “xbox”",
                                        "ticket_type": "xbox", "visual": False, "scope": "", "large": False,
                                        "stages": ["understand", "plan", "implement", "verify", "deliver"], "conditional": {},
                                        "skills": ["nova-xbox-game", "verification-before-completion"], "guidance": "", "operability": None})
    db.kv_set(f"task_xbox_{tid}", {"enabled": True})
    st = {"implementation": {"status": "done", "at": now, "detail": "NOVA verification: verified"},
          "native_build": {"status": "done", "at": now, "detail": "clang version 23.1.6 (x86_64-w64-mingw32uwp)"},
          "package_validated": {"status": "done", "at": now, "detail": "signed by CN=NOVA-Xbox-Developer; digests verified"},
          "ready": {"status": "done", "at": now, "detail": "signed package ready"},
          "deployed": {"status": "done", "at": now, "detail": "installed Nova.FirstContact_1.0.0.3_x64__demo (simulated)"},
          "launched": {"status": "done", "at": now, "detail": "started; the game's process is running (simulated)"}}
    bid = db.x("INSERT INTO xbox_builds(task_id,run,created,identity,name,version,stages,facts,package,sha256,size) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (tid, 1, now, "Nova.FirstContact", "FirstContact", "1.0.0.3", json.dumps(st),
                                               json.dumps({"tests": {"ok": True, "passed": 32, "total": 32}}), "", "0" * 64, 128229)).lastrowid
    for action, detail in (("deploy", "installed Nova.FirstContact_1.0.0.3_x64__demo (simulated)"),
                           ("launch", "started; the game's process is running (simulated)")):
        db.x("INSERT INTO xbox_jobs(build_id,action,status,created,claimed,finished,result) VALUES(?,?,?,?,?,?,?)",
             (bid, action, "done", now, now, now, json.dumps({"ok": True, "detail": detail})))
    # Live Game Studio: a second build with a browser version (a stub page standing in for the Godot web export).
    web = json.dumps({"tests": {"ok": True, "passed": 32, "total": 32}, "web": {
        "ok": True, "engine_version": "3.6.stable.official.de2f0f147", "version": "1.0.0", "unpacked": True,
        "source": {"commit": "0c7fbd3" + "0" * 33, "dirty": False}, "note": "preview stub standing in for the web export"}})
    wid = db.x("INSERT INTO xbox_builds(task_id,run,created,identity,name,version,stages,facts,package,sha256,size) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (tid, 1, now + 1, "Nova.FirstContact", "FirstContact", "1.0.0.4", json.dumps(st),
                                               web, "", "0" * 64, 0)).lastrowid
    wdir = Path(data_dir) / "xbox" / "builds" / str(wid) / "web"
    wdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(ROOT) / "dev" / "live-demo" / "index.html", wdir / "index.html")
    shutil.copy2(Path(ROOT) / "agent" / "xbox" / "engines" / "godot3" / "live" / "nova-live.js", wdir / "nova-live.js")
    db.kv_set("xbox_console", {"host": "192.168.1.134", "port": 11443, "name": "XBOX", "pin_sha256": ""})
    db.x("INSERT INTO xbox_relays(name,token_hash,created,last_seen,info) VALUES(?,?,?,?,?)",
         ("Demo relay (simulated)", "demo-" + secrets.token_hex(8), now, now + 10 ** 7,
          json.dumps({"version": "1.0.0", "platform": "Windows 11", "console": {
              "reachable": True, "auth": "ok", "pin_ok": True, "identity_ok": True, "dev_mode": True,
              "os_version": "10.0.26100.9662", "machine_name": "XBOX", "checked_at": now}})))


def seed_demo_studio(db, data_dir: str) -> int:
    """A Game Studio project whose preview build is dev/studio-demo (a stub answering the NovaStudioBridge commands in
    place of a Unity WebGL build). No GitHub in the preview: saving, builds and the Asset Library answer with errors."""
    now = time.time()
    web = json.dumps({"web": {"ok": True, "engine_version": "6000.3.10f1", "version": "1.0.0", "unpacked": True,
                              "source": {"commit": "5" * 40, "dirty": False}, "note": "preview stub standing in for a Unity WebGL build"},
                      "studio": {"project": 1}})
    wid = db.x("INSERT INTO xbox_builds(task_id,run,created,identity,name,version,stages,facts,package,sha256,size) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (0, 0, now, "Nova.StudioDemo", "StudioDemo", "1.0.0.0", "{}", web, "", "0" * 64, 0)).lastrowid
    wdir = Path(data_dir) / "xbox" / "builds" / str(wid) / "web"
    wdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(ROOT) / "dev" / "studio-demo" / "index.html", wdir / "index.html")
    shutil.copy2(Path(ROOT) / "agent" / "xbox" / "engines" / "godot3" / "live" / "nova-live.js", wdir / "nova-live.js")
    state = {"schema": 1, "revision": 3, "objects": {}, "spawned": [], "deleted": []}
    pid = db.x("INSERT INTO gs_projects(name,repo,branch,origin,state,base_revision,remote_sha,build_id,created,updated) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)", ("Boat Attack (demo)", "demo/boat-attack-studio", "nova-studio",
                                              json.dumps({"kind": "link", "status": "ready"}), json.dumps(state), 3, "", wid, now, now)).lastrowid
    db.x("INSERT INTO gs_checkpoints(project_id,revision,message,commit_sha,blob_sha,state,created) VALUES(?,?,?,?,?,?,?)",
         (pid, 3, "loaded from GitHub", "6" * 40, "", json.dumps(state), now))
    # a public project whose import job is still running (shows the "Finish import" notice)
    db.x("INSERT INTO gs_projects(name,repo,branch,origin,state,base_revision,remote_sha,build_id,created,updated) "
         "VALUES(?,?,?,?,?,?,?,?,?,?)", ("Imported (demo)", "demo/imported-studio", "nova-studio",
                                        json.dumps({"kind": "imported", "status": "importing", "upstream": "demo/upstream",
                                                    "licence": {"ok": True, "name": "MIT License"}}),
                                        json.dumps({"schema": 1, "revision": 0, "objects": {}, "spawned": [], "deleted": []}),
                                        0, "", None, now, now))
    seed_demo_director(db, data_dir, pid)
    return pid


def _demo_png(w: int, h: int, pixel) -> bytes:
    """A tiny PNG drawn in pure Python (the preview has no image library): stands in for a Unity capture."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + bytes(c for x in range(w) for c in pixel(x / w, y / h)) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def seed_demo_director(db, data_dir: str, pid: int) -> None:
    """Two simulated Live Director captures (before/after) so the timeline and comparison can be seen in the preview.
    They are drawn here, not taken from a PC: the detail text says so."""
    shots = Path(data_dir) / "xbox" / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    now = time.time()

    def game(dark):
        def px(x, y):
            if y < 0.45:                                            # sky
                return (int(90 + 80 * y), int(140 + 60 * y), 220) if not dark else (40, 50, int(90 + 40 * y))
            boat = abs(x - 0.5) < 0.08 and 0.5 < y < 0.58
            if boat:
                return (230, 90, 40) if not dark else (90, 40, 30)
            wave = int(20 * ((x * 37 + y * 11) % 1))
            return (20, 90 + wave, 140 + wave) if not dark else (10, 40 + wave // 2, 70)
        return px

    def scene(x, y):
        if int(x * 24) % 4 == 0 or int(y * 14) % 3 == 0:
            return (110, 110, 118)
        return (70, 72, 80)
    for i, dark in enumerate((True, False)):
        jid = db.x("INSERT INTO xbox_jobs(build_id,action,status,created,claimed,finished,result,params) VALUES(NULL,?,?,?,?,?,?,?)",
                   ("unity_capture", "done", now - 600 + i * 300, now - 600 + i * 300, now - 590 + i * 300,
                    json.dumps({"ok": True, "detail": "demo capture (simulated in the preview, not from a real PC)",
                                "screenshot": True, "captures": ["game", "scene"]}),
                    json.dumps({"project_id": pid}))).lastrowid
        (shots / f"{jid}-game.png").write_bytes(_demo_png(320, 180, game(dark)))
        (shots / f"{jid}-scene.png").write_bytes(_demo_png(320, 180, scene))


def seed_long_task(db, n: int) -> int:
    """A finished task with `n` realistic events (long text, tool inputs and outputs at the controller's clip sizes), to
    measure how the task page behaves after hours of work. Only with PREVIEW_LONG_TASK=<n>; never in the default preview."""
    now = time.time() - n * 3
    tid = db.x("INSERT INTO tasks(created,updated,state,repo,base,model,prompt,outcome,runs,files_changed,started,ended) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (now, now + n * 3, "done", "demo/long", "main", "vellur-coder",
                                                   "Demo: a long task with many events", "completed", 1, 40, now, now + n * 3)).lastrowid
    filler = "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 70
    rows = []
    for i in range(n):
        k = i % 5
        if k == 0:
            kind, data = "text", {"text": f"Step {i}: " + filler[:2500]}
        elif k == 1:
            kind, data = "thinking", {"text": filler[:2000]}
        elif k == 4:
            kind, data = "step", {"reason": "tool-calls", "tokens": {"input": 9000, "output": 300}}
        else:
            kind, data = "tool", {"tool": "bash", "status": "completed", "title": f"command {i}", "exit": 0, "ms": 1200,
                                  "input": {"command": f"npm test -- --run {i} " + "x" * 400, "description": "Run tests"},
                                  "output": filler[:4000]}
        rows.append((tid, now + i * 3, 1, kind, json.dumps(data)))
    db.x("BEGIN")
    for r in rows:
        db.x("INSERT INTO task_events(task_id,ts,run,kind,data) VALUES(?,?,?,?,?)", r)
    db.x("COMMIT")
    return tid


async def main() -> None:
    ctrl = build()
    ctrl.env = replace(ctrl.env, agent_runner_url="http://demo.invalid", agent_runner_secret="preview-only-runner-secret-000")
    cid, tid = seed(ctrl.db)
    upstream = DemoUpstream()
    router = Router(ctrl, transport=httpx.MockTransport(upstream.handler))
    configure_demo(ctrl, router)
    runner = DemoRunner()
    manager = AgentManager(ctrl, router, runner_transport=httpx.MockTransport(runner.handler),
                           github_transport=httpx.MockTransport(demo_github), poll_seconds=0.5)
    real_auth = os.environ.get("PREVIEW_REAL_AUTH") == "1"
    if real_auth:
        Auth(ctrl.db).set_password(os.environ.get("PREVIEW_AUTH_PASSWORD") or "preview-temporary-password", True)
    admin_app = build_admin(ctrl, router=router, agent=manager)
    seed_demo_image(admin_app, ctrl.db, cid, tid)
    seed_demo_xbox(ctrl.db, ctrl.env.data_dir)
    seed_demo_studio(ctrl.db, ctrl.env.data_dir)
    if os.environ.get("PREVIEW_LONG_TASK"):
        print("long task:", seed_long_task(ctrl.db, int(os.environ["PREVIEW_LONG_TASK"])), flush=True)
    app =admin_app if real_auth else AsOwner(admin_app)
    port = int(os.environ.get("PORT", "4173"))
    await uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")).serve()


if __name__ == "__main__":
    asyncio.run(main())
