"""Runtime Integrity Standard (docs/RUNTIME-INTEGRITY.md): a browser build that starts is not a healthy game.

nova-webcheck plays the real web build in a sandboxed frame like Live Game and judges errors by signature and rate;
the quality gate turns its verdict into a mandatory check; Live Game's frame and the check's frame stay identical."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app import quality

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-webcheck"
LIVE = ROOT / "agent" / "xbox" / "engines" / "godot3" / "live"

spec = importlib.util.spec_from_file_location("vellur_runner_rt", ROOT / "agent" / "runner.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def _web(runtime):
    return {"ok": True, "runtime": runtime}


def test_gate_fails_an_error_storm_and_never_passes_a_check_that_did_not_run():
    storm = {"ran": True, "ok": False, "verdict": "error_storm", "seconds": 60,
             "errors": {"total": 980, "unique": 1, "rate_per_s": 16.3},
             "problems": ['error storm: "Uncaught SecurityError" ×980 (16.3/s, bridge) in menu_idle, gameplay_idle']}
    [c] = quality._web_runtime_checks(_web(storm))
    assert c["id"] == "web_runtime_health" and c["status"] == "failed" and c["mandatory"]
    assert "error storm" in c["detail"]

    [c] = quality._web_runtime_checks(_web({"ran": False, "unavailable": True, "detail": "nova-webcheck is not installed"}))
    assert c["status"] == "unavailable"

    healthy = {"ran": True, "ok": True, "verdict": "healthy", "seconds": 62, "errors": {"total": 0, "unique": 0, "rate_per_s": 0},
               "phases": [{"name": "menu_idle"}, {"name": "gameplay_idle"}], "warnings": ["2 engine warnings at boot"]}
    [c] = quality._web_runtime_checks(_web(healthy))
    assert c["status"] == "passed" and "menu_idle, gameplay_idle" in c["detail"] and "warnings" in c["detail"]

    # no browser build, a failed export, or an older build without the check: nothing is claimed either way
    assert quality._web_runtime_checks(None) == []
    assert quality._web_runtime_checks({"ok": False, "runtime": storm}) == []
    assert quality._web_runtime_checks({"ok": True}) == []


def test_runner_reports_unavailable_without_the_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "WEBCHECK", str(tmp_path / "missing-tool"))
    r = runner.web_runtime({"id": 1}, str(tmp_path), str(tmp_path), str(tmp_path / "out"))
    assert r["ran"] is False and r["unavailable"] is True


def test_a_tool_that_runs_out_of_time_is_unverified_not_a_game_defect(tmp_path, monkeypatch):
    """Task 56 (2026-12-08): the Unity WebGL build ran in software rendering, nova-webcheck was killed at 420 s and the
    gate called the game "unresponsive", spending an automatic correction on something the agent cannot fix."""
    fake = tmp_path / "slow-webcheck"
    fake.write_text("#!/bin/sh\nsleep 5\n")
    fake.chmod(0o755)
    monkeypatch.setattr(runner, "WEBCHECK", str(fake))
    monkeypatch.setattr(runner, "WEBCHECK_TIMEOUT", 0.5)
    monkeypatch.setattr(runner, "browser_exe", lambda: "/bin/true")
    monkeypatch.setattr(runner, "node_path", lambda: "")
    monkeypatch.setattr(runner, "task_tmp", lambda t: str(tmp_path))
    r = runner.web_runtime({"id": 1}, str(tmp_path), str(tmp_path / "web"), str(tmp_path / "out"))
    assert r["ran"] is False and r["unavailable"] is True and "did not finish" in r["detail"]
    [c] = quality._web_runtime_checks(_web(r))
    assert c["status"] == "unavailable"
    assert "budget_s" in TOOL.read_text()      # the tool stops its own script in time and reports what it played


def test_runner_bounds_the_game_settings_and_keeps_only_the_summary(tmp_path, monkeypatch):
    seen = {}
    fake = tmp_path / "fake-webcheck"
    fake.write_text("#!/bin/sh\necho \"$1\" > " + str(tmp_path / "args.json") + "\n"
                    "echo '{\"ok\":true,\"ran\":true,\"verdict\":\"healthy\",\"events\":[1,2,3],"
                    "\"signatures\":[{\"signature\":\"x\",\"count\":2,\"secret\":1}]}'\n")
    fake.chmod(0o755)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "nova-xbox.json").write_text(json.dumps({"webcheck": {"idle_s": 9999, "play_s": 1, "script": [{"wait": 1}] * 500}}))
    monkeypatch.setattr(runner, "WEBCHECK", str(fake))
    monkeypatch.setattr(runner, "browser_exe", lambda: "/bin/true")
    monkeypatch.setattr(runner, "node_path", lambda: "")
    monkeypatch.setattr(runner, "task_tmp", lambda t: str(tmp_path))
    r = runner.web_runtime({"id": 1}, str(proj), str(tmp_path / "web"), str(tmp_path / "out"))
    seen = json.loads((tmp_path / "args.json").read_text())
    assert seen["idle_s"] == 120 and seen["play_s"] == 10 and len(seen["script"]) == 200 and seen["video"] is True
    assert r["verdict"] == "healthy" and "events" not in r
    assert r["signatures"] == [{"signature": "x", "level": None, "source": None, "count": 2, "rate_per_s": None,
                                "first_s": None, "last_s": None, "phases": None, "example": None}]


def test_live_game_and_the_check_use_the_same_sandboxed_frame():
    src = TOOL.read_text()
    view = (ROOT / "frontend" / "src" / "views" / "LiveView.tsx").read_text()
    sandbox = re.search(r"const FRAME_SANDBOX = '([^']+)'", src).group(1)
    allow = re.search(r"const FRAME_ALLOW = '([^']+)'", src).group(1)
    assert f'sandbox="{sandbox}"' in view
    assert f'allow="{allow}"' in view
    # the check serves the build with Live Game's own headers (CSP sandbox, no same-origin)
    assert "allow-same-origin" not in sandbox


def _browser():
    for c in (os.environ.get("PW_CHROMIUM", ""), runner.browser_exe()):
        if c and os.access(c, os.X_OK):
            return c
    return ""


SHORT = [{"phase": "menu_idle", "wait": 2}, {"phase": "gameplay", "press": "A", "hold": 0.2, "after": 2}]


@pytest.mark.parametrize("kind", ["healthy", "storm", "slow"])
def test_webcheck_plays_a_real_page_and_finds_a_recurring_error(tmp_path, kind):
    """Real Chromium and the real nova-live.js bridge; the page is the preview stub (dev/live-demo), not an engine."""
    exe = _browser()
    npm_root = runner.node_path()
    if not (shutil.which("node") and exe and npm_root and any((Path(npm_root) / m).is_dir() for m in ("playwright-core", "playwright"))):
        pytest.skip("node, playwright-core or a browser is missing")
    web = tmp_path / "web"
    web.mkdir()
    page = (ROOT / "dev" / "live-demo" / "index.html").read_text()
    if kind == "storm":
        page = page.replace("</body>", '<script>setInterval(function(){console.error('
                            '"SCRIPT ERROR: Invalid get index on base Nil at res://player.gd:12")},100)</script></body>')
    if kind == "slow":   # a game at 2 fps (software rendering): a 0.2 s press would fall between two frames
        page = page.replace("fps: 60", "fps: 2")
    (web / "index.html").write_text(page)
    shutil.copy2(LIVE / "nova-live.js", web / "nova-live.js")
    opts = {"dir": str(web), "outdir": str(tmp_path / "out"), "exe": exe, "script": SHORT}
    r = subprocess.run(["node", str(TOOL), json.dumps(opts)], capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, NODE_PATH=npm_root))
    data = json.loads(r.stdout)
    assert data["ran"] is True and [p["name"] for p in data["phases"]] == ["boot", "menu_idle", "gameplay"]
    assert json.loads((tmp_path / "out" / "webcheck.json").read_text())["verdict"] == data["verdict"]
    [step] = data["steps"]
    assert step["press"] == "A" and step["asked_s"] == 0.2
    if kind == "slow":   # held for 3 of the game's own frames, so a game polling once per frame sees it
        assert step["hold_s"] == 1.5
    else:
        assert step["hold_s"] == 0.2
    if kind in ("healthy", "slow"):
        assert data["ok"] is True and data["verdict"] == "healthy" and data["errors"]["total"] == 0
    else:
        assert data["ok"] is False and data["verdict"] == "error_storm"
        [sig] = data["signatures"]
        assert sig["source"] == "game" and sig["count"] >= 20 and "res://player.gd:#" in sig["signature"]
        assert set(sig["phases"]) >= {"menu_idle", "gameplay"}


def test_cleanup_never_removes_a_run_that_is_still_finishing(tmp_path, monkeypatch):
    """Owner report 2026-12-08 (task 59): a run stopped at its time limit is "timeout" while its checkpoint is written,
    with `ended` still empty. cleanup() counted it as the oldest task and deleted the live workspace."""
    monkeypatch.setattr(runner, "tasks", {})
    monkeypatch.setattr(runner, "KEEP_TASKS", 2)
    for tid in range(1, 5):                                   # four old, completely finished executions
        d = tmp_path / f"t{tid}"
        d.mkdir()
        runner.tasks[tid] = {"state": "done", "ended": 1000.0 + tid, "proc": None, "dir": str(d)}
    live = tmp_path / "t59"
    live.mkdir()
    runner.tasks[59] = {"state": "timeout", "ended": None, "proc": object(), "dir": str(live)}
    runner.cleanup()
    assert 59 in runner.tasks and live.is_dir()
    assert sorted(runner.tasks) == [3, 4, 59]


def test_preview_pages_get_in_memory_storage_inside_the_owners_sandbox():
    """Task 61 (2026-12-08): the owner's preview link is sandboxed (no allow-same-origin), so `localStorage` threw at
    start and the game showed a white page, while the agent's own (unsandboxed) preview worked. The preview shim gives
    such pages in-memory storage; checked in real Chromium with the PREVIEW_HEADERS CSP when written."""
    html = runner.in_preview(b"<html><head></head><body></body></html>", 5)
    assert b"Object.defineProperty(window,n" in html and b"'localStorage','sessionStorage'" in html
    assert b"document,'cookie'" in html and html.index(b"localStorage") < html.index(b"<body>")
