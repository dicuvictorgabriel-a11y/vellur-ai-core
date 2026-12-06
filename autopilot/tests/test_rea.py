"""REA (application analysis) integration: runner tool registry, OpenCode config, evidence, controller policy, tickets.

The real end-to-end path (runner → OpenCode → REA over MCP) is exercised by dev/rea_e2e.py, which needs the opencode
and rea programs; these tests cover every NOVA-side rule without them.
"""
import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

from test_agent import ADMIN, WRITE, agents, wait_final  # noqa: F401  (agents is a fixture)

RUNNER = Path(__file__).resolve().parents[2] / "agent" / "runner.py"


@pytest.fixture
def runner_mod(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORK", str(tmp_path / "work"))
    spec = importlib.util.spec_from_file_location("agent_runner_rea", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_rea(tmp_path, names=("analyze_javascript_application", "open_binary", "capture_electron_scenario",
                              "start_build_computer", "decompile_all", "analyze_web_bundle")):
    """A fake installed REA package: bin/rea → pkg/scripts/rea.mjs, with its catalog, plus the wrapper."""
    pkg = tmp_path / "pkg"
    (pkg / "scripts").mkdir(parents=True)
    (pkg / "dist").mkdir()
    script = pkg / "scripts" / "rea.mjs"
    script.write_text("#!/bin/sh\necho 6.9.0\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    (pkg / "dist" / "mcp-catalog.json").write_text(json.dumps({"tools": [{"name": n} for n in names]}))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "rea").symlink_to(script)
    wrapper = bindir / "nova-rea-mcp"
    wrapper.write_text("#!/bin/sh\n")
    wrapper.chmod(0o755)
    return bindir


def test_ordinary_tasks_get_no_mcp_server(runner_mod):
    cfg = runner_mod.opencode_config({"model": "vellur-coder", "proxy_url": "http://p", "proxy_token": "t"})
    assert "mcp" not in cfg and "tools" not in cfg


def test_rea_is_registered_only_when_requested_and_installed(runner_mod, tmp_path, monkeypatch):
    meta = {"model": "vellur-coder", "proxy_url": "http://p", "proxy_token": "t", "tools": ["rea"], "max_minutes": 10}
    monkeypatch.setenv("PATH", "/nonexistent")
    assert "mcp" not in runner_mod.opencode_config(meta)                 # not installed → nothing offered
    bindir = fake_rea(tmp_path)
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    t = {"dir": str(tmp_path / "work" / "t1")}
    cfg = runner_mod.opencode_config(meta, t)
    server = cfg["mcp"]["rea"]
    assert server["type"] == "local" and server["command"] == [str(bindir / "nova-rea-mcp")]
    env = server["environment"]
    assert env["REA_MCP_TOOL_FAMILIES"] == runner_mod.REA_STATIC_FAMILIES and "browser" not in env["REA_MCP_TOOL_FAMILIES"]
    assert env["NOVA_REA_STATE"] == os.path.join(t["dir"], "rea") and env["PATH"].startswith(str(bindir))
    assert env["NOVA_REA_BIN"].endswith("/rea") and env["REA_MCP_OUTPUT_SCHEMA_PROFILE"] == "compact"
    assert env["NOVA_REA_CPU_SECONDS"] == str(10 * 60 + 120)
    deny = cfg["tools"]
    # allowlist: catalog tools outside it are denied; runtime/launch tools always denied
    assert "rea_analyze_javascript_application" not in deny and "rea_open_binary" not in deny
    assert deny["rea_decompile_all"] is False and deny["rea_capture_electron_scenario"] is False
    assert deny["rea_start_build_computer"] is False and deny["rea_list_browser_targets"] is False
    assert deny["rea_analyze_web_bundle"] is False                        # web tools only with the web option


def test_web_analysis_needs_the_option_and_a_browser(runner_mod, tmp_path, monkeypatch):
    bindir = fake_rea(tmp_path)
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    meta = {"model": "vellur-coder", "proxy_url": "p", "proxy_token": "t", "tools": ["rea"], "tool_options": {"rea": {"web": True}}}
    monkeypatch.setattr(runner_mod, "find_browser", lambda: "")
    assert "browser" not in runner_mod.opencode_config(meta)["mcp"]["rea"]["environment"]["REA_MCP_TOOL_FAMILIES"]
    monkeypatch.setattr(runner_mod, "find_browser", lambda: "/opt/chrome")
    cfg = runner_mod.opencode_config(meta)
    env = cfg["mcp"]["rea"]["environment"]
    assert env["REA_MCP_TOOL_FAMILIES"].endswith(",browser") and env["REA_BROWSER_EXECUTABLE"] == "/opt/chrome"
    assert "rea_analyze_web_bundle" not in cfg["tools"] and cfg["tools"]["rea_list_browser_targets"] is False


def test_tool_catalog_reports_real_availability(runner_mod, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    rea = runner_mod.tool_catalog()[0]
    assert rea["installed"] is False and all(c["status"] == "unavailable" for c in rea["capabilities"])
    bindir = fake_rea(tmp_path)
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    runner_mod._tool_cache.update(rea_version=None, rea_catalog=None)
    rea = runner_mod.tool_catalog()[0]
    caps = {c["id"]: c for c in rea["capabilities"]}
    assert rea["installed"] and rea["version"] == "6.9.0"
    assert caps["javascript"]["status"] == "available" and caps["native"]["status"] == "unavailable"
    assert "not installed" in caps["native"]["missing"] and caps["web"]["dynamic"] is True


def test_evidence_is_validated_redacted_and_confined(runner_mod, tmp_path):
    d = tmp_path / "work" / "t5"
    ev = d / "repo" / ".nova" / "evidence"
    ev.mkdir(parents=True)
    (ev / "evidence.json").write_text(json.dumps({
        "summary": "uses key sk-or-v1-" + "a" * 40,
        "findings": [{"kind": "observed", "title": "Search index", "evidence": [{"tool": "rea_trace_application_feature", "ref": "ev_1"}]},
                     {"kind": "observed", "title": "No citation"},
                     {"kind": "made-up", "title": "Odd kind"}],
        "limitations": ["static only"]}))
    (ev / "REPORT.md").write_text("token: ghp_" + "b" * 30)
    (ev / "link.json").symlink_to("/etc/passwd")
    (d / "events.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"type": "tool_use", "run": 1, "part": {"tool": "rea_analyze_javascript_application",
                                                "state": {"status": "completed", "input": {"input_path": "/w/app"},
                                                          "output": "x" * 50, "time": {"start": 10, "end": 30}}}},
        {"type": "tool_use", "run": 1, "part": {"tool": "bash", "state": {"status": "completed"}}}]) + "\n")
    out = runner_mod.read_evidence({"dir": str(d)})
    e = out["evidence"]
    assert "[redacted]" in e["summary"] and "sk-or-v1" not in json.dumps(out)
    assert "ghp_" not in out["documents"][0]["text"]
    assert [f["kind"] for f in e["findings"]] == ["observed", "observed", "assumption"]
    assert any("cites no evidence" in p for p in out["problems"]) and any("made-up" in p for p in out["problems"])
    assert [f["name"] for f in out["files"]] == ["REPORT.md", "evidence.json"]          # the symlink is ignored
    assert out["calls"] == [{"run": 1, "tool": "analyze_javascript_application", "status": "completed",
                             "input": '{"input_path": "/w/app"}', "output_chars": 50, "error": "", "ms": 20}]


def test_evidence_folder_symlink_outside_workspace_is_refused(runner_mod, tmp_path):
    d = tmp_path / "work" / "t6"
    (d / "repo" / ".nova").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "evidence.json").write_text('{"summary": "secret"}')
    (d / "repo" / ".nova" / "evidence").symlink_to(outside)
    out = runner_mod.read_evidence({"dir": str(d)})
    assert out["evidence"] is None and out["files"] == []


def test_oversized_or_invalid_evidence_is_reported_not_read(runner_mod, tmp_path):
    d = tmp_path / "work" / "t7"
    ev = d / "repo" / ".nova" / "evidence"
    ev.mkdir(parents=True)
    (ev / "evidence.json").write_text("{not json")
    assert "not valid JSON" in runner_mod.read_evidence({"dir": str(d)})["problems"][0]
    (ev / "evidence.json").write_text(" " * (runner_mod.MAX_EVIDENCE_JSON + 1))
    assert "larger than 1 MB" in runner_mod.read_evidence({"dir": str(d)})["problems"][0]


def test_nova_folder_is_never_published(runner_mod):
    assert ".nova/" in runner_mod.EXCLUDES


def test_wrapper_sets_limits_and_runs_outside_the_target():
    text = (RUNNER.parent / "nova-rea-mcp").read_text()
    assert 'cd "$state"' in text and "ulimit -t" in text and "ulimit -f" in text and 'exec nice -n 10' in text
    assert "rea-stderr.log" in text and os.access(RUNNER.parent / "nova-rea-mcp", os.X_OK)


def test_dockerfile_pins_rea_without_install_scripts():
    text = (RUNNER.parent / "Dockerfile").read_text()
    assert "ARG REA_VERSION=6.9.0" in text and "--ignore-scripts rea-agents@${REA_VERSION}" in text
    assert "older than REA needs" in text                                   # stale Node base is reported, not hidden
    assert "COPY nova-rea-mcp /usr/local/bin/nova-rea-mcp" in text


# ── controller policy ───────────────────────────────────────────────────────────────────────
async def test_rea_task_requires_authorization_and_target(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    base = {"prompt": "Investigate the editor", "repo": "o/r", "tools": ["rea"]}
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json=base)
    assert r.status_code == 400 and r.json()["error"] == "not_authorized"
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={**base, "analysis": {"authorized": True}})
    assert r.status_code == 400 and "target" in r.json()["message"]
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={**base, "tools": ["nmap"], "analysis": {"authorized": True, "target": "x"}})
    assert r.status_code == 400 and "unknown agent tool" in r.json()["message"]


async def test_rea_task_sends_tools_and_instructions_and_keeps_them_for_follow_ups(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.runs = [runner.runs[0], runner.runs[0]]
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={
        "prompt": "Investigate the editor", "repo": "o/r", "tools": ["rea"],
        "analysis": {"authorized": True, "target": "dist/ (compiled bundle I own)"}})
    tid = r.json()["id"]
    await wait_final(mgr, tid)
    assert runner.meta["tools"] == ["rea"] and runner.meta["tool_options"] == {"rea": {"web": False}}
    assert "rea_analyze_javascript_application" in runner.meta["prompt"] and "dist/ (compiled bundle I own)" in runner.meta["prompt"]
    assert "Do NOT execute or open the target" in runner.meta["prompt"] and ".nova/evidence/evidence.json" in runner.meta["prompt"]
    await admin.post(f"/autopilot/api/agent/tasks/{tid}/messages", headers=WRITE, json={"text": "Now trace the presets"})
    await wait_final(mgr, tid)
    assert runner.messages[-1]["tools"] == ["rea"]
    # turning REA off applies to later runs of an existing task
    ctrl.settings.update({"agent_tools_rea": False})
    await admin.post(f"/autopilot/api/agent/tasks/{tid}/messages", headers=WRITE, json={"text": "One more"})
    await wait_final(mgr, tid)
    assert runner.messages[-1]["tools"] == []


async def test_disabled_rea_and_web_option_are_refused(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    body = {"prompt": "Investigate the editor", "tools": ["rea"], "analysis": {"authorized": True, "target": "app.asar"}}
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={**body, "tool_options": {"rea": {"web": True}}})
    assert r.status_code == 403 and "dynamic web analysis" in r.json()["message"]
    ctrl.settings.update({"agent_tools_rea_web": True})
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={**body, "tool_options": {"rea": {"web": True}}})
    assert r.status_code == 200
    await wait_final(mgr, r.json()["id"])
    assert runner.meta["tool_options"] == {"rea": {"web": True}} and "Dynamic analysis IS allowed" in runner.meta["prompt"]
    ctrl.settings.update({"agent_tools_rea": False})
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json=body)
    assert r.status_code == 403 and r.json()["error"] == "tool_disabled"


async def test_evidence_endpoint_caches_results_for_after_cleanup(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    evidence = {"evidence": {"summary": "s", "findings": [{"id": "F1", "kind": "observed", "title": "t", "detail": "", "evidence": []}]},
                "problems": [], "documents": [], "files": [], "calls": [{"tool": "analyze_javascript_application", "status": "completed"}]}
    real = runner.handler

    def handler(req):
        if req.url.path.endswith("/evidence"):
            import httpx
            return httpx.Response(200, json=evidence) if not getattr(runner, "gone", False) else httpx.Response(404)
        return real(req)

    mgr.runner._transport.handler = handler
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={
        "prompt": "Investigate the editor", "tools": ["rea"], "analysis": {"authorized": True, "target": "app"}})
    tid = r.json()["id"]
    await wait_final(mgr, tid)
    assert ctrl.db.kv_get(f"task_evidence_{tid}")["calls"][0]["tool"] == "analyze_javascript_application"  # saved at run end
    runner.gone = True
    j = (await admin.get(f"/autopilot/api/agent/tasks/{tid}/evidence", headers=ADMIN)).json()
    assert j["source"] == "saved" and j["evidence"]["summary"] == "s" and j["tools"]["tools"] == ["rea"]
    # a recreated, empty workspace does not hide the saved evidence
    runner.gone = False
    evidence.update(evidence=None, calls=[])
    j = (await admin.get(f"/autopilot/api/agent/tasks/{tid}/evidence", headers=ADMIN)).json()
    assert j["source"] == "saved" and j["evidence"]["summary"] == "s"
    # the execution record tells the UI to show the Evidence tab; ordinary tasks do not
    assert (await admin.get(f"/autopilot/api/agent/tasks/{tid}", headers=ADMIN)).json()["tools"] == ["rea"]
    r = await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={"prompt": "Fix the header"})
    await wait_final(mgr, r.json()["id"])
    assert (await admin.get(f"/autopilot/api/agent/tasks/{r.json()['id']}", headers=ADMIN)).json()["tools"] == []


async def test_tools_status_and_doctor_endpoints(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    real = runner.handler

    def handler(req):
        import httpx
        if req.url.path == "/tools":
            return httpx.Response(200, json={"tools": [{"id": "rea", "installed": True, "version": "6.9.0", "capabilities": []}]})
        if req.url.path == "/tools/rea/doctor":
            return httpx.Response(200, json={"healthy": True, "tools": 90, "checked_at": 1})
        if req.url.path == "/tools/browser/doctor":
            return httpx.Response(200, json={"healthy": True, "rendered": True, "checked_at": 1})
        return real(req)

    mgr.runner._transport.handler = handler
    j = (await admin.get("/autopilot/api/agent/tools", headers=ADMIN)).json()
    assert j["tools"][0]["version"] == "6.9.0"
    assert {k: j["settings"][k] for k in ("agent_tools_rea", "agent_tools_rea_web")} == {"agent_tools_rea": True, "agent_tools_rea_web": False}
    assert "agent_quality_gate" in j["settings"] and j["settings"]["agent_quality_corrections"] == 2
    j = (await admin.post("/autopilot/api/agent/tools/rea/doctor", headers=WRITE)).json()
    assert j["healthy"] is True
    # The browser NOVA verifies pages with has its own check (Settings → Agent tools).
    j = (await admin.post("/autopilot/api/agent/tools/browser/doctor", headers=WRITE)).json()
    assert j["healthy"] is True and j["rendered"] is True
    assert (await admin.post("/autopilot/api/agent/tools/nmap/doctor", headers=WRITE)).status_code == 404


async def test_outdated_agent_workspace_is_explained_not_called_an_expired_task(agents):
    """Owner report 2026-12-03: after an update whose agent image was not rebuilt, Tools said 'the workspace of this
    task no longer exists'. A runner without /tools must be reported as an outdated agent, with the fix."""
    ctrl, router, mgr, runner, gh, admin = agents()
    real = runner.handler

    def handler(req):
        import httpx
        if req.url.path.startswith("/tools"):
            return httpx.Response(404, json={"error": "not found"})
        return real(req)

    mgr.runner._transport.handler = handler
    j = (await admin.get("/autopilot/api/agent/tools", headers=ADMIN)).json()
    assert j["runner"] == "outdated" and "older version" in j["error"] and "sudo vac agent enable" in j["error"]
    assert "no longer exists" not in j["error"] and j["settings"]["agent_tools_rea"] is True
    r = await admin.post("/autopilot/api/agent/tools/rea/doctor", headers=WRITE)
    assert r.status_code == 409 and r.json()["error"] == "runner_outdated"


async def test_analysis_request_ticket_carries_tools(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "How does the material editor work? Build a similar original one.", "type": "analysis", "repo": "o/r"})
    assert r.status_code == 400 and "target" in r.json()["message"]
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "How does the material editor work? Build a similar original one.", "type": "analysis",
        "repo": "o/r", "analysis_target": "https://example.app (my own app)"})
    assert r.status_code == 400 and r.json()["error"] == "not_authorized"
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "How does the material editor work? Build a similar original one.", "type": "analysis",
        "repo": "o/r", "analysis_target": "dist/app.js (my own build)", "analysis_authorized": True,
        "expected_output": "an original editor component with tests"})
    t = r.json()
    assert r.status_code == 200 and t["profile"] == "analysis" and t["options"]["analysis"]["target"] == "dist/app.js (my own build)"
    await wait_final(mgr, t["task_id"])
    assert runner.meta["tools"] == ["rea"] and "Expected output: an original editor component" in runner.meta["prompt"]
    ctrl.settings.update({"agent_tools_rea": False})
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Another analysis", "type": "analysis", "analysis_target": "x", "analysis_authorized": True})
    assert r.status_code == 403
    assert not ctrl.db.one("SELECT 1 FROM tickets WHERE title='Another analysis'")   # refused before anything is stored


def test_missing_evidence_json_names_the_exact_file(runner_mod, tmp_path):
    """Owner report 2026-12-06: the check said only "missing or invalid"; the agent guessed a wrong folder."""
    d = tmp_path / "t"
    (d / "repo").mkdir(parents=True)
    assert "does not exist" in runner_mod.read_evidence({"dir": str(d)})["problems"][0]
    (d / "repo" / ".nova" / "evidence").mkdir(parents=True)
    (d / "repo" / ".nova" / "evidence" / "c2-transition-evidence.json").write_text("{}")
    out = runner_mod.read_evidence({"dir": str(d)})
    assert out["evidence"] is None
    assert ".nova/evidence/evidence.json is missing (found: c2-transition-evidence.json)" in out["problems"][0]


def test_evidence_with_objects_instead_of_lists_is_read_not_fatal(runner_mod):
    """Owner report 2026-12-06: verification failed with "unhashable type: 'slice'" (an object where a list belongs)."""
    ev, problems = runner_mod.validate_evidence({
        "question": "q", "summary": "s", "target": {"kind": "repository", "ref": "x"},
        "findings": [{"kind": "observed", "title": "t", "evidence": {"tool": "rea", "ref": "ev_1", "excerpt": "e"}},
                     {"kind": "observed", "title": "u", "evidence": "ev_2"}],
        "tests": {"command": "nova-unity check", "status": "ok"}, "limitations": "static only"})
    assert [f["evidence"][0]["ref"] for f in ev["findings"]] == ["ev_1", "ev_2"]
    assert ev["tests"] == [{"command": "nova-unity check", "status": "ok"}] and ev["limitations"] == ["static only"]
    assert any("tests should be a JSON list" in p for p in problems)
    ev, problems = runner_mod.validate_evidence({"findings": {"a": 1}, "unknowns": 5})
    assert ev["findings"] and any("findings should be a JSON list" in p for p in problems)
    assert any("unknowns should be a JSON list, not int" in p for p in problems)


def test_cites_keep_dot_folders(runner_mod, tmp_path):
    """Owner report 2026-12-06: cites of `.nova/evidence/...` were read as `nova/evidence/...` and judged missing."""
    repo = tmp_path / "repo"
    (repo / ".nova" / "evidence").mkdir(parents=True)
    (repo / ".nova" / "evidence" / "check.log").write_text("nova-unity check: ok\n")
    (repo / "src").mkdir()
    (repo / "src" / "a.cs").write_text("class Ball {}\n")
    rows = runner_mod.check_cites(str(repo), [
        {"id": "R1", "path": ".nova/evidence/check.log", "quote": "check: ok"},
        {"id": "R2", "path": "`./.nova/evidence/check.log`", "quote": "ok"},
        {"id": "R3", "path": "./src/a.cs", "quote": "class Ball"},
        {"id": "R4", "path": "/src/a.cs", "quote": "Ball"},
        {"id": "R5", "path": "../outside.txt", "quote": "x"},
    ])
    assert [(r["exists"], r["found"]) for r in rows] == [(True, True), (True, True), (True, True), (True, True),
                                                       (False, None)]
    assert rows[0]["path"] == ".nova/evidence/check.log"
