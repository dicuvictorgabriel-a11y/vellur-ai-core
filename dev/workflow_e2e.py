"""End-to-end check of NOVA's workflow & design intelligence with REAL processes (docs/intelligence/).

    NOVA's classifier (autopilot/app/workflow.py) → real NOVA runner (agent/runner.py, per-task skills folder)
    → real OpenCode (`opencode run`, native skills) → a real skill load, the real UI/UX Pro Max search script
    → NOVA's verification with the real Impeccable detector → NOVA's judge (advisory design check).

Only the language model is replaced by a *scripted* OpenAI-compatible server (no LLM, no network, no cost). It records
what OpenCode really sends the model, so the listing overhead of the skills is measured, not estimated.

Four tasks run through the same runner:
  none      — "skills": [] → no skill listed (zero point for the listing cost);
  baseline  — no "skills" key (an older controller): every installed skill is listed;
  visual    — "Create a website for a bakery…" → full design workflow; the model loads `nova-design` with the skill
              tool, runs ui-ux-pro-max's search.py, writes a page with a gradient headline, and NOVA's detector flags it;
  backend   — "The export endpoint crashes…" → debugging skills only, no design skill listed.

Usage: python3 dev/workflow_e2e.py [--out docs/intelligence/evidence/workflow-e2e.json]
Environment: OPENCODE_BIN (opencode 1.19.5 on PATH otherwise), NOVA_IMPECCABLE (impeccable binary),
NOVA_PLAYWRIGHT_SKILL (folder holding playwright-cli/SKILL.md, optional).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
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
SKILLS = os.path.join(ROOT, "agent", "skills")
SECRET = "e2e-secret-" + "w" * 24
sys.path.insert(0, os.path.join(ROOT, "autopilot"))
from app import quality as qa  # noqa: E402  (pure modules: no FastAPI, no database)
from app import workflow as wf  # noqa: E402

LESSON = "Include an allergen note alongside the menu prices."

VISUAL = """Create a website for a small bakery: a menu, opening hours and a contact form.

Acceptance criteria (the owner checks these):
- The page shows the menu with prices
- The page works on a phone-width screen

Request NOVA-0051 · Software development. Implement the change in the repository."""

BACKEND = """The /api/export endpoint crashes with a traceback when the invoice list is empty.

Request NOVA-0052 · Software development. Implement the change in the repository."""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Crumb &amp; Co</title><style>
body{font:16px/1.5 Georgia,serif;margin:0 auto;max-width:42rem;padding:1rem;color:#2b2118;background:#fbf7f1}
h1{background:linear-gradient(90deg,#7c3aed,#3b82f6);-webkit-background-clip:text;background-clip:text;color:transparent}
</style></head><body><h1>Crumb &amp; Co</h1><h2>Menu</h2><ul><li>Sourdough loaf — 6 €</li><li>Croissant — 2 €</li></ul>
</body></html>
"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    return ""


class ScriptedModel:
    def __init__(self, installed: list[str]):
        self.installed = installed
        self.task = ""
        self.requests: dict[str, list[dict]] = {}
        self.tool_results: dict[str, list[str]] = {}
        self.final: dict[str, str] = {}

    def decide(self, body: dict) -> dict:
        msgs = body.get("messages") or []
        if not body.get("tools"):
            return {"text": "Task"}
        system = "\n".join(text_of(m.get("content")) for m in msgs if m.get("role") == "system")
        cwd = (re.search(r"Working directory:\s*(\S+)", system) or [None, ""])[1]
        calls = [c for m in msgs if m.get("role") == "assistant" for c in (m.get("tool_calls") or [])]
        self.tool_results[self.task] = [text_of(m.get("content")) for m in msgs if m.get("role") == "tool"]
        step = len(calls)
        if self.task == "visual":
            learned = any(LESSON in result for result in self.tool_results[self.task])
            page = PAGE.replace("</body>", "<p>Allergen details on request</p></body>") if learned else PAGE
            self.applied_lesson = learned and step >= 3
            plan = [("skill", {"name": "nova-design"}),
                    ("bash", {"command": 'python3 "$NOVA_SKILLS/ui-ux-pro-max/scripts/search.py" '
                                         '"bakery small business warm local" --design-system', "description": "design search"}),
                    ("write", {"filePath": os.path.join(cwd, "index.html"), "content": page})]
            if step < len(plan):
                return {"tool": plan[step][0], "args": plan[step][1]}
            text = ("## Summary\nBakery page.\n## Acceptance\n- C1: done — `index.html` `Sourdough loaf`\n"
                    "- C2: done — `index.html` `width=device-width`\nSTATUS: COMPLETE")
        else:
            text = "## Summary\nNothing to change in this scripted run.\nSTATUS: PARTIAL"
        self.final[self.task] = text
        return {"text": text}

    def handler(self):
        model = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                msgs = body.get("messages") or []
                system = "\n".join(text_of(m.get("content")) for m in msgs if m.get("role") == "system")
                if body.get("tools"):
                    model.requests.setdefault(model.task, []).append({
                        "system_chars": len(system), "tools_bytes": len(json.dumps(body["tools"])),
                        "tool_names": sorted(t.get("function", {}).get("name", "") for t in body["tools"]),
                        "skills_listed": [n for n in model.installed if re.search(r"\b" + re.escape(n) + r"\b", system
                                                                                    + json.dumps(body["tools"]))]})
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
                    chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": f"call_{time.time_ns()}", "type": "function",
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


def tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("README.md")
        payload = b"# Project\n"
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def run_task(rport, mport, model, tid, name, prompt, skills, timeout, addenda=None):
    model.task = name
    meta = {"id": tid, "prompt": prompt, "model": "vellur-coder", "proxy_url": f"http://127.0.0.1:{mport}/v1",
            "proxy_token": "scripted", "max_minutes": 5}
    if skills is not None:
        meta["skills"] = skills
    if addenda:
        meta["skill_addenda"] = addenda
    call(rport, "POST", "/tasks", meta)
    call(rport, "PUT", f"/tasks/{tid}/source", raw=tarball())
    call(rport, "POST", f"/tasks/{tid}/start")
    deadline, state = time.time() + timeout, {}
    while time.time() < deadline:
        state = call(rport, "GET", f"/tasks/{tid}")
        if state.get("state") not in ("created", "running"):
            break
        time.sleep(1)
    return state


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args()
    # The image's skills folder: the vendored skills plus playwright-cli (installed by @playwright/cli in the image).
    skills_root = tempfile.mkdtemp(prefix="nova-skills-")
    for n in os.listdir(SKILLS):
        if os.path.isfile(os.path.join(SKILLS, n, "SKILL.md")):
            os.symlink(os.path.join(SKILLS, n), os.path.join(skills_root, n))
    pw = os.environ.get("NOVA_PLAYWRIGHT_SKILL", "")
    if pw and os.path.isfile(os.path.join(pw, "playwright-cli", "SKILL.md")):
        os.symlink(os.path.join(pw, "playwright-cli"), os.path.join(skills_root, "playwright-cli"))
    installed = sorted(os.listdir(skills_root))
    model = ScriptedModel(installed)
    mport, rport = free_port(), free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", mport), model.handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    work = tempfile.mkdtemp(prefix="nova-workflow-e2e-")
    env = dict(os.environ, AGENT_WORK=work, AGENT_RUNNER_SECRET=SECRET, AGENT_PORT=str(rport), NOVA_SKILLS=skills_root)
    runner = subprocess.Popen([sys.executable, RUNNER], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                call(rport, "GET", "/healthz")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        wv = wf.classify(VISUAL, len(qa.build_checklist(VISUAL)["criteria"]))
        wb = wf.classify(BACKEND, len(qa.build_checklist(BACKEND)["criteria"]))
        from app.db import DB
        from app.knowledge import Knowledge
        from app.learning import Learning

        dbfile = os.path.join(work, "knowledge.db")
        writer = Learning(Knowledge(DB(dbfile)))
        receipt = writer.execute({"action": "save", "skill": "nova-design", "title": "Menu accessibility",
                                  "lesson": LESSON}, "owner/bakery", 11, 12)
        reader = Learning(Knowledge(DB(dbfile)))
        addenda = reader.addenda("owner/bakery", wv["skills"])
        assert receipt["persisted"] and not reader.addenda("owner/unrelated", wv["skills"])

        cv = qa.build_checklist(VISUAL)
        pv = VISUAL + wf.prompt_section(wv) + qa.prompt_section(cv)
        states = {
            "none": run_task(rport, mport, model, 4, "none", BACKEND, [], a.timeout),
            "baseline": run_task(rport, mport, model, 1, "baseline", BACKEND, None, a.timeout),
            "visual": run_task(rport, mport, model, 2, "visual", pv, wv["skills"], a.timeout, addenda),
            "backend": run_task(rport, mport, model, 3, "backend", BACKEND + wf.prompt_section(wb), wb["skills"], a.timeout),
        }
        claims = qa.parse_acceptance(model.final.get("visual", ""))
        spec = qa.verify_spec(cv, claims, False, None, design=wv["visual"])
        spec["browser"] = False                    # the browser gate is proven by dev/quality_e2e.py
        facts = call(rport, "POST", "/tasks/2/verify", spec, timeout=300)
        verdict = qa.judge(cv, claims, facts, "COMPLETE", design=True)
        design_check = next((c for c in verdict["checks"] if c["id"] == "design"), {})
        results = model.tool_results.get("visual", [])

        def first(name):
            r = model.requests.get(name) or [{}]
            return r[0]

        out = {
            "installed_skills": installed,
            "classification": {"visual": {k: wv[k] for k in ("class", "reason", "scope", "skills", "stages")},
                               "backend": {k: wb[k] for k in ("class", "reason", "scope", "skills", "stages")}},
            "states": {k: {"state": v.get("state"), "exit": v.get("exit"), "error": v.get("error")} for k, v in states.items()},
            "listing": {k: {"skills_listed": first(k).get("skills_listed"), "system_chars": first(k).get("system_chars"),
                            "tools_bytes": first(k).get("tools_bytes"), "requests": len(model.requests.get(k) or [])}
                        for k in ("none", "baseline", "visual", "backend")},
            "prompt_section_chars": {"visual": len(wf.prompt_section(wv)), "backend": len(wf.prompt_section(wb))},
            "persisted_lesson_applied": (
                getattr(model, "applied_lesson", False)
                and "Allergen details on request" in open(os.path.join(work, "t2", "repo", "index.html"), encoding="utf-8").read()
            ) if os.path.isfile(os.path.join(work, "t2", "repo", "index.html")) else False,
            "skill_body_loaded": any("NOVA design method" in r for r in results),
            "design_search_ran": any("PATTERN" in r.upper() or "STYLE" in r.upper() for r in results[1:2]),
            "design_search_output_chars": len(results[1]) if len(results) > 1 else 0,
            "design_facts": {k: facts.get("design", {}).get(k) for k in ("ran", "files", "total", "counts", "reason")},
            "design_check": design_check, "delivery": verdict["delivery"],
            "delivery_note": "the browser check is deliberately not run here (dev/quality_e2e.py proves it), so the gate "
                             "reports it missing and the delivery is not verified; the design check stays advisory",
            "checks": [(c["id"], c["status"], c["mandatory"], c["detail"][:160]) for c in verdict["checks"]],
            "criteria": [(c["id"], c["status"], c["why"][:120]) for c in verdict["criteria"]],
        }
        vis, back, base = (set(out["listing"][k]["skills_listed"] or []) for k in ("visual", "backend", "baseline"))
        out["ok"] = bool(
            all(s["state"] == "done" for s in out["states"].values())
            and vis == set(wv["skills"]) & set(installed) and back == set(wb["skills"]) & set(installed)
            and base == set(installed) and not out["listing"]["none"]["skills_listed"] and out["skill_body_loaded"] and out["design_search_output_chars"] > 500
            and out["persisted_lesson_applied"] and design_check.get("status") == "warning" and "gradient-text" in (out["design_facts"]["counts"] or {}))
        text = json.dumps(out, indent=2, ensure_ascii=False)
        print(text)
        if a.out:
            os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
            with open(a.out, "w") as f:
                f.write(text + "\n")
        if not out["ok"]:
            for t in ("t1", "t2", "t3", "t4"):
                log = os.path.join(work, t, "log")
                if os.path.exists(log):
                    sys.stderr.write(f"--- {t}\n" + open(log, errors="replace").read()[-2500:])
        return 0 if out["ok"] else 1
    finally:
        runner.terminate()
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
