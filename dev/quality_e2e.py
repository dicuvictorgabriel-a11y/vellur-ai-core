"""End-to-end check of NOVA's quality gate with REAL processes (docs/QUALITY.md).

    real NOVA runner (agent/runner.py) → real OpenCode (`opencode run`) → real files in the task workspace
    → NOVA's verification (/tasks/{id}/verify: syntax, tests, nova-browser-check in headless Chromium)
    → NOVA's judge (autopilot/app/quality.py) → one automatic correction in the SAME OpenCode session.

Only the language model is replaced: a small OpenAI-compatible server plays a *scripted* model (no LLM, no network,
no cost). It reproduces the REA benchmark failure:
  run 1: writes a WebGL2 page whose canvas never draws and that lacks the mandatory Reset button, then claims
         `STATUS: success` with an Acceptance section citing code that does not exist;
         → NOVA must reject it (WebGL not rendered, citation not found) although the JS syntax passes and HTTP is 200;
  run 2: receives NOVA's correction prompt, opens NOVA's screenshot with the `read` tool (vision on: the model must
         receive an image), fixes the page and cites real code → NOVA must verify it.

Usage (needs `opencode` 1.19.5, Node with playwright(-core) resolvable from `npm root -g`, a Chromium headless shell):
    python3 dev/quality_e2e.py [--out docs/quality/e2e-result.json] [--shots docs/quality]
Environment: OPENCODE_BIN, VELLUR_BROWSER (browser executable), NOVA_AXE (axe.min.js), NOVA_SKILLS (skills folder
holding playwright-cli/SKILL.md, to measure the skill listing), NOVA_BROWSER_CHECK (default: agent/nova-browser-check).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUNNER = os.path.join(ROOT, "agent", "runner.py")
SECRET = "e2e-secret-" + "q" * 24
sys.path.insert(0, os.path.join(ROOT, "autopilot"))
from app import quality as qa  # noqa: E402  (pure module: no FastAPI, no database)

REQUEST = """Build a small WebGL2 ring viewer as a static page (index.html).

Acceptance criteria (the owner checks these):
- The page draws a coloured ring scene with WebGL2 on a full-width canvas
- A Reset button returns the view to its starting angle
- The page works on a phone-width screen without horizontal scrolling

Request NOVA-0042 · Feature. Ring viewer"""

BROKEN = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Ring viewer</title><body style="margin:0;background:#000">
<h1 style="color:#eee;font:16px system-ui;position:absolute;left:12px">Ring City</h1>
<canvas id="view" style="display:block;width:100vw;height:80vh"></canvas>
<script>
// The context is created but nothing is ever drawn: the canvas stays empty.
const gl = document.getElementById('view').getContext('webgl2');
</script></body></html>
"""

FIXED = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Ring viewer</title><body style="margin:0;background:#000">
<h1 style="color:#eee;font:16px system-ui;margin:8px 12px">Ring City</h1>
<canvas id="view" style="display:block;width:100%;height:70vh"></canvas>
<button id="reset" type="button" style="margin:8px 12px">Reset view</button>
<script>
const c = document.getElementById('view'), gl = c.getContext('webgl2');
let angle = 0.6;
document.getElementById('reset').addEventListener('click', () => { angle = 0; });
function frame(t) {
  c.width = c.clientWidth; c.height = c.clientHeight;
  gl.viewport(0, 0, c.width, c.height);
  gl.enable(gl.SCISSOR_TEST);
  for (let i = 0; i < 12; i++) {           // twelve ring segments, each its own colour
    gl.scissor(i * c.width / 12, c.height * 0.2, c.width / 12 + 1, c.height * 0.6);
    gl.clearColor(0.5 + 0.5 * Math.sin(angle + i), 0.4 + 0.3 * Math.cos(i), 1 - i / 12, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
  }
  angle += 0.01;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script></body></html>
"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ScriptedModel:
    def __init__(self):
        self.requests: list[dict] = []
        self.images_received = 0
        self.final_texts: list[str] = []

    @staticmethod
    def _text(content) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        return ""

    @staticmethod
    def _images(content) -> int:
        if isinstance(content, list):
            return sum(1 for p in content if isinstance(p, dict) and p.get("type") in ("image_url", "image", "input_image"))
        return 0

    def decide(self, body: dict) -> dict:
        msgs = body.get("messages") or []
        if not body.get("tools"):
            return {"text": "Ring viewer"}                   # title requests without tools
        system = "\n".join(self._text(m.get("content")) for m in msgs if m.get("role") == "system")
        cwd = (re.search(r"Working directory:\s*(\S+)", system) or [None, ""])[1]
        users = [self._text(m.get("content")) for m in msgs if m.get("role") == "user"]
        correcting = any("NOVA verified your result" in u for u in users)
        # Messages after the prompt of the current run (OpenCode may add user messages of its own, e.g. an image
        # opened by `read`, so the anchor is the run's prompt, not the last user message).
        anchor = max((i for i, m in enumerate(msgs) if m.get("role") == "user"
                      and (not correcting or "NOVA verified your result" in self._text(m.get("content")))), default=0)
        if not correcting:
            anchor = min((i for i, m in enumerate(msgs) if m.get("role") == "user"), default=0)
        current = msgs[anchor + 1:]
        calls = [c for m in current if m.get("role") == "assistant" for c in (m.get("tool_calls") or [])]
        names = [c.get("function", {}).get("name") for c in calls]
        self.images_received = max(self.images_received, sum(self._images(m.get("content")) for m in msgs))
        if len(calls) > 6:
            return {"text": "Stopped.\nSTATUS: BLOCKED"}
        index = os.path.join(cwd, "index.html")
        if not correcting:
            if "write" not in names:
                return {"tool": "write", "args": {"filePath": index, "content": BROKEN}}
            text = ("## Summary\nBuilt the ring viewer.\n## Done\n- WebGL2 ring scene\n- Reset button\n- phone layout\n"
                    "## Acceptance\n"
                    "- C1: done — `index.html` `getContext('webgl2')`\n"
                    "- C2: done — `index.html` `id=\"reset\"`\n"
                    "- C3: done — `index.html` `width=device-width`\n"
                    "STATUS: success")
            self.final_texts.append(text)
            return {"text": text}
        shot = os.path.join(cwd, ".nova", "verify", "verify-r1-desktop.png")
        if "read" not in names and os.path.exists(shot):
            return {"tool": "read", "args": {"filePath": shot}}
        if "write" not in names:
            return {"tool": "write", "args": {"filePath": index, "content": FIXED}}
        text = ("## Summary\nThe canvas now draws twelve ring segments and the Reset button exists.\n"
                "## Acceptance\n"
                "- C1: done — `index.html` `gl.clear(gl.COLOR_BUFFER_BIT)`\n"
                "- C2: done — `index.html` `id=\"reset\"`\n"
                "- C3: done — `index.html` `width=device-width`\n"
                "STATUS: COMPLETE")
        self.final_texts.append(text)
        return {"text": text}

    def handler(self):
        model = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                system = "\n".join(model._text(m.get("content")) for m in body.get("messages") or [] if m.get("role") == "system")
                users = [model._text(m.get("content")) for m in body.get("messages") or [] if m.get("role") == "user"]
                model.requests.append({"tools": len(body.get("tools") or []), "messages": len(body.get("messages") or []),
                                       "tools_bytes": len(json.dumps(body.get("tools") or [])),
                                       "system_chars": len(system), "first_user_chars": len(users[0]) if users else 0,
                                       "skill_listed": "playwright-cli" in json.dumps(body.get("tools") or []) + system})
                step = model.decide(body)
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()

                def chunk(delta, finish=None):
                    data = {"id": "e2e", "object": "chat.completion.chunk", "created": int(time.time()),
                            "model": body.get("model", "m"), "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    if finish:
                        data["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
                    self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
                    self.wfile.flush()

                if "tool" in step:
                    chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": f"call_{len(model.requests)}", "type": "function",
                                                                "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]})
                    chunk({}, "tool_calls")
                else:
                    chunk({"role": "assistant", "content": step["text"]})
                    chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        return H


def call(port, method, path, body=None, raw=None, timeout=60):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"x-runner-secret": SECRET, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def wait(port, timeout):
    deadline, state = time.time() + timeout, {}
    while time.time() < deadline:
        state = call(port, "GET", "/tasks/1")
        if state.get("state") not in ("created", "running"):
            break
        time.sleep(1)
    return state


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--shots", default="", help="copy NOVA's verification screenshots to this folder")
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args()
    model = ScriptedModel()
    mport, rport = free_port(), free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", mport), model.handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    work = tempfile.mkdtemp(prefix="nova-quality-e2e-")
    env = dict(os.environ, AGENT_WORK=work, AGENT_RUNNER_SECRET=SECRET, AGENT_PORT=str(rport))
    env.setdefault("NOVA_BROWSER_CHECK", os.path.join(ROOT, "agent", "nova-browser-check"))
    runner = subprocess.Popen([sys.executable, RUNNER], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                call(rport, "GET", "/healthz")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        checklist = qa.build_checklist(REQUEST)
        section = qa.prompt_section(checklist)
        meta = {"id": 1, "prompt": REQUEST + "\n" + section, "model": "vellur-coder", "vision": True,
                "proxy_url": f"http://127.0.0.1:{mport}/v1", "proxy_token": "scripted", "max_minutes": 5}
        call(rport, "POST", "/tasks", meta)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("README.md")
            payload = b"# Ring viewer\n"
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        call(rport, "PUT", "/tasks/1/source", raw=buf.getvalue())
        call(rport, "POST", "/tasks/1/start")
        s1 = wait(rport, a.timeout)

        def verify(previous=None):
            claims = qa.parse_acceptance(model.final_texts[-1] if model.final_texts else "")
            spec = qa.verify_spec(checklist, claims, False, previous)
            t0 = time.time()
            facts = call(rport, "POST", "/tasks/1/verify", spec, timeout=600)
            # Both scripted reports end with a word the controller maps to COMPLETE (app/agent.py status_claim:
            # "success" → COMPLETE), i.e. the agent claims the work is finished.
            verdict = qa.judge(checklist, claims, facts, "COMPLETE", False)
            return facts, verdict, round(time.time() - t0, 1)

        f1, v1, sec1 = verify()
        shots1 = [v["screenshot"] for v in (f1.get("browser") or {}).get("viewports") or [] if v.get("screenshot")]
        correction = qa.correction_prompt(v1, 1, 2, shots1, True)
        call(rport, "POST", "/tasks/1/message", {"prompt": correction, "vision": True})
        s2 = wait(rport, a.timeout)
        sys.stderr.write(f"run1 {s1.get('state')} run2 {s2.get('state')} exit {s2.get('exit')} err {s2.get('error')}\n")
        passed = {c["id"] for c in v1["checks"] if c["status"] == "passed"}
        prev = {k: {"fingerprint": fp, "passed": k in passed} for k, fp in (f1.get("fingerprints") or {}).items()}
        f2, v2, sec2 = verify(prev)

        def brief(verdict):
            return {"delivery": verdict["delivery"], "correctable": verdict["correctable"],
                    "failed": verdict["failed"], "blockers": verdict["blockers"],
                    "checks": [(c["id"], c["status"], c["detail"][:160]) for c in verdict["checks"]],
                    "criteria": [(c["id"], c["status"], c.get("why", "")[:120]) for c in verdict["criteria"]]}

        def browser_brief(facts):
            b = facts.get("browser") or {}
            return {"ran": b.get("ran"), "version": (b.get("browser") or {}).get("version"), "webgl2": b.get("webgl2"),
                    "seconds": b.get("seconds"),
                    "viewports": [{"name": v["name"], "status": v.get("status"), "contexts": v.get("contexts"),
                                   "canvases": v.get("canvases"), "overflow_x": v.get("overflow_x"),
                                   "screenshot": v.get("screenshot"), "interactions": v.get("interactions"),
                                   "axe": [x["id"] for x in v.get("axe") or []]} for v in b.get("viewports") or []]}

        tool_requests = [r for r in model.requests if r["tools"]]
        result = {
            "run1": {"state": s1.get("state"), "exit": s1.get("exit"), "claim": "STATUS: success",
                     "verify_seconds": sec1, "browser": browser_brief(f1), "syntax": f1.get("syntax"), "verdict": brief(v1)},
            "correction_prompt_chars": len(correction),
            "run2": {"state": s2.get("state"), "exit": s2.get("exit"), "verify_seconds": sec2, "reused": f2.get("reused"),
                     "browser": browser_brief(f2), "verdict": brief(v2)},
            "same_session": bool(s2.get("session")) and s2.get("session") == s1.get("session"),
            "image_parts_received_by_model": model.images_received,
            "overhead": {"checklist_prompt_chars": len(section), "criteria": len(checklist["criteria"]),
                         "model_requests_total": len(model.requests), "model_requests_with_tools": len(tool_requests),
                         "tool_schema_bytes_per_request": max((r["tools_bytes"] for r in tool_requests), default=0),
                         "system_chars_per_request": max((r["system_chars"] for r in tool_requests), default=0),
                         "playwright_cli_skill_listed": any(r["skill_listed"] for r in tool_requests)},
        }
        ok = (s1.get("state") == "done" and v1["delivery"] == "failed" and v1["correctable"]
              and "webgl" in v1["failed"] and s2.get("state") == "done" and v2["delivery"] == "verified"
              and result["same_session"])
        result["vision_delivered"] = model.images_received > 0
        result["ok"] = ok
        if a.shots:
            os.makedirs(a.shots, exist_ok=True)
            for n in os.listdir(os.path.join(work, "t1", "shots")):
                if n.startswith("verify-"):
                    shutil.copyfile(os.path.join(work, "t1", "shots", n), os.path.join(a.shots, "e2e-" + n))
        text = json.dumps(result, indent=2)
        print(text)
        if a.out:
            with open(a.out, "w") as f:
                f.write(text + "\n")
        if not ok:
            log = os.path.join(work, "t1", "log")
            if os.path.exists(log):
                sys.stderr.write(open(log, errors="replace").read()[-4000:])
        return 0 if ok else 1
    finally:
        runner.terminate()
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
