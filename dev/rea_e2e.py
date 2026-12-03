"""End-to-end check of NOVA's REA integration with REAL processes.

    real NOVA runner (agent/runner.py)  →  real OpenCode (`opencode run`)  →  REA MCP server (stdio, via nova-rea-mcp)

Only the language model is replaced: a small OpenAI-compatible server plays a *scripted* model. It is deterministic
(no LLM, no network, no cost) and decides each step from what it receives:
  1. it records the tool list OpenCode advertises (must contain rea_* tools, must not contain the denied ones);
  2. it calls `rea_analyze_javascript_application` on the compiled target;
  3. from REA's actual answer it writes `.nova/evidence/evidence.json` and `REPORT.md` with OpenCode's `write` tool,
     quoting REA's output as the evidence excerpt;
  4. it ends with a report.
The runner's `/tasks/{id}/evidence` endpoint must then return the evidence and the recorded REA call.

Usage (needs Node 22.23+, `opencode` 1.19.5 and `rea` 6.9.0 on PATH or via env):
    python3 dev/rea_e2e.py [--target /abs/path/to/compiled/app] [--out result.json]
The default target is dev/fixtures/rea-target/dist: a tiny material editor written for this test (sources in src/).
Environment: OPENCODE_BIN, NOVA_REA_BIN (rea executable), NOVA_REA_WRAPPER (agent/nova-rea-mcp).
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
RUNNER = os.path.join(HERE, "..", "agent", "runner.py")
SECRET = "e2e-secret-" + "x" * 24


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ScriptedModel:
    def __init__(self, target: str):
        self.target = target
        self.requests: list[dict] = []
        self.advertised: list[list[str]] = []

    @staticmethod
    def _text(content) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        return ""

    def decide(self, body: dict) -> dict:
        msgs = body.get("messages") or []
        tools = [t.get("function", {}).get("name", "") for t in body.get("tools") or []]
        if not tools:
            return {"text": "REA analysis"}                     # title / summary requests without tools
        self.advertised.append(tools)
        system = "\n".join(self._text(m.get("content")) for m in msgs if m.get("role") == "system")
        cwd = (re.search(r"Working directory:\s*(\S+)", system) or [None, ""])[1]
        results = [m for m in msgs if m.get("role") == "tool"]
        calls = [c for m in msgs if m.get("role") == "assistant" for c in (m.get("tool_calls") or [])]
        names = [c.get("function", {}).get("name") for c in calls]
        if len(calls) > 6:                                   # never loop: a real model would stop and report
            return {"text": "## Summary\nStopped: the expected tools did not work.\nSTATUS: BLOCKED"}
        if "rea_analyze_javascript_application" not in names:
            return {"tool": "rea_analyze_javascript_application",
                    "args": {"input_path": self.target, "detail": "summary", "analysis_timeout_ms": 300000,
                             "max_heap_mb": 768}}
        rea_out = ""
        for c, r in zip(calls, results):
            if c.get("function", {}).get("name") == "rea_analyze_javascript_application":
                rea_out = self._text(r.get("content"))
        if names.count("write") == 0:
            modules = sorted(set(re.findall(r"[\w./-]+\.(?:js|html)", rea_out)))[:12]
            exports = sorted(set(re.findall(r"\b(materialStyle|PRESETS|roughness|metalness)\b", rea_out)))
            evidence = {
                "question": "How does the target implement its interactive material editor?",
                "target": {"kind": "compiled-javascript-bundle", "ref": self.target},
                "summary": "REA statically reconstructed the compiled bundle. Findings below cite REA's own output.",
                "findings": [
                    {"id": "F1", "kind": "observed", "title": "Application files recovered by REA",
                     "detail": "Files listed in REA's application inventory: " + (", ".join(modules) or "none reported"),
                     "evidence": [{"tool": "rea_analyze_javascript_application", "ref": self.target,
                                   "excerpt": rea_out[:600]}]},
                    {"id": "F2", "kind": "recovered" if exports else "assumption",
                     "title": "Identifiers related to the material editor",
                     "detail": ("Identifiers present in REA's result: " + ", ".join(exports)) if exports
                     else "REA's result did not name the editor's identifiers; this is not established.",
                     "evidence": [{"tool": "rea_analyze_javascript_application", "ref": "result text",
                                   "excerpt": rea_out[:300]}] if exports else []},
                    {"id": "F3", "kind": "decision", "title": "Original implementation approach",
                     "detail": "Implement a new editor in the destination project from these observations; copy no code.",
                     "evidence": []},
                ],
                "limitations": ["Scripted model: findings are limited to text REA returned; no LLM interpretation."],
                "recommendations": ["Use the recovered structure as a reference for an original component."],
            }
            return {"tool": "write", "args": {"filePath": os.path.join(cwd, ".nova", "evidence", "evidence.json"),
                                              "content": json.dumps(evidence, indent=2)}}
        if names.count("write") == 1:
            return {"tool": "write", "args": {"filePath": os.path.join(cwd, ".nova", "evidence", "REPORT.md"),
                                              "content": "# Analysis report\n\nREA was called through MCP and its "
                                                         "answer is quoted in evidence.json.\n"}}
        return {"text": "## Summary\nInvestigated the target with REA; evidence is in .nova/evidence.\n"
                        "## Done\n- REA analysis\n- evidence.json\n## Not done\n- implementation (scripted model)\n"
                        "STATUS: PARTIAL"}

    def handler(self):
        model = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                model.requests.append({"path": self.path, "tools": len(body.get("tools") or []),
                                       "messages": len(body.get("messages") or []),
                                       "tools_bytes": len(json.dumps(body.get("tools") or []))})
                step = model.decide(body)
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()

                def chunk(delta, finish=None):
                    data = {"id": "e2e", "object": "chat.completion.chunk", "created": int(time.time()),
                            "model": body.get("model", "m"),
                            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    if finish:
                        data["usage"] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
                    self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
                    self.wfile.flush()

                if "tool" in step:
                    chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": f"call_{len(model.requests)}",
                                                                "type": "function",
                                                                "function": {"name": step["tool"],
                                                                             "arguments": json.dumps(step["args"])}}]})
                    chunk({}, "tool_calls")
                else:
                    chunk({"role": "assistant", "content": step["text"]})
                    chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        return H


def call(port, method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"x-runner-secret": SECRET, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default=os.path.join(HERE, "fixtures", "rea-target", "dist"),
                    help="compiled application to analyse (default: NOVA's own fixture, written for this test)")
    ap.add_argument("--out", default="")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--baseline", action="store_true", help="run without REA to measure the tool-description size")
    a = ap.parse_args()
    model = ScriptedModel(os.path.abspath(a.target))
    mport, rport = free_port(), free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", mport), model.handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    work = tempfile.mkdtemp(prefix="nova-rea-e2e-")
    env = dict(os.environ, AGENT_WORK=work, AGENT_RUNNER_SECRET=SECRET, AGENT_PORT=str(rport))
    runner = subprocess.Popen([sys.executable, RUNNER], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                call(rport, "GET", "/healthz")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        tools = call(rport, "GET", "/tools")["tools"]
        meta = {"id": 1, "prompt": "Investigate how the target implements its material editor. Use REA.",
                "model": "vellur-coder", "proxy_url": f"http://127.0.0.1:{mport}/v1", "proxy_token": "scripted",
                "max_minutes": 5, "tools": [] if a.baseline else ["rea"], "tool_options": {"rea": {"web": False}}}
        call(rport, "POST", "/tasks", meta)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("README.md")
            payload = b"# Destination project\n"
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        call(rport, "PUT", "/tasks/1/source", raw=buf.getvalue())
        call(rport, "POST", "/tasks/1/start")
        deadline = time.time() + a.timeout
        state = {}
        while time.time() < deadline:
            state = call(rport, "GET", "/tasks/1")
            if state.get("state") not in ("created", "running"):
                break
            time.sleep(1)
        evidence = call(rport, "GET", "/tasks/1/evidence")
        cfg = json.load(open(os.path.join(work, "t1", "home", "opencode.json")))
        advertised = sorted({n for lst in model.advertised for n in lst})
        rea_tools = [n for n in advertised if n.startswith("rea_")]
        result = {
            "runner_tools": tools,
            "opencode_mcp": {k: {"command": v["command"], "families": v["environment"]["REA_MCP_TOOL_FAMILIES"]}
                             for k, v in cfg.get("mcp", {}).items()},
            "denied_in_config": sorted(cfg.get("tools", {})),
            "task_state": state.get("state"), "exit": state.get("exit"),
            "advertised_rea_tools": len(rea_tools),
            "denied_but_advertised": sorted(set(cfg.get("tools", {})) & set(advertised)),
            "rea_calls": evidence.get("calls"),
            "evidence_findings": [(f["id"], f["kind"], f["title"]) for f in (evidence.get("evidence") or {}).get("findings", [])],
            "evidence_problems": evidence.get("problems"),
            "documents": [d["name"] for d in evidence.get("documents", [])],
            "model_requests": len(model.requests),
            "tool_schema_bytes_per_request": max((r["tools_bytes"] for r in model.requests), default=0),
        }
        ok = (state.get("state") == "done" and len(rea_tools) > 0 and not result["denied_but_advertised"]
              and any(c["tool"] == "analyze_javascript_application" and c["status"] == "completed" for c in evidence.get("calls") or [])
              and bool(result["evidence_findings"]))
        result["ok"] = ok
        text = json.dumps(result, indent=2)
        print(text)
        if a.out:
            with open(a.out, "w") as f:
                f.write(text)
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
