"""NOVA Project Console (docs/XBOX.md): the native build tool, the quality checks, the controller's build store,
signing, relay pairing/jobs and the separate delivery states. No console and no network are involved: the relay is
simulated through its HTTP API, packages are real openappx packages."""
import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import quality as qa
from app import workflow as wfi
from app.tickets import TYPES
from test_agent import ADMIN, WRITE, agents, wait_final  # noqa: F401  (agents is a fixture)

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-xbox"
TEMPLATE = ROOT / "agent" / "xbox" / "games" / "first-contact"


def load_tool():
    loader = importlib.machinery.SourceFileLoader("nova_xbox", str(TOOL))
    spec = importlib.util.spec_from_loader("nova_xbox", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def toolchain_ready() -> bool:
    tc = Path(os.environ.get("NOVA_XBOX_TOOLCHAIN", "/opt/llvm-mingw")) / "bin" / "x86_64-w64-mingw32uwp-clang++"
    return tc.exists()


needs_toolchain = pytest.mark.skipif(not toolchain_ready() and os.environ.get("NOVA_XBOX_REQUIRED") != "1",
                                     reason="llvm-mingw not installed (CI installs it and sets NOVA_XBOX_REQUIRED=1)")


def xbox_cli(*args, cwd=None):
    env = dict(os.environ)
    import sys
    env.setdefault("NOVA_XBOX_PYTHON", sys.executable)    # openappx is installed in the test environment
    p = subprocess.run([sys.executable, str(TOOL), "--json", *args], capture_output=True, text=True, env=env, cwd=cwd,
                       timeout=600)
    return p.returncode, json.loads(p.stdout[p.stdout.index("{"):])


# ── the build tool ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_headless_gameplay_tests_of_first_contact_pass(tmp_path):
    if not (shutil.which("clang++") or shutil.which("g++")):
        pytest.skip("no host C++ compiler")
    code, out = xbox_cli("init", str(tmp_path / "g"))
    assert code == 0 and (tmp_path / "g" / "nova-xbox.json").is_file()
    code, out = xbox_cli("test", str(tmp_path / "g"))
    assert code == 0, out
    assert out["ran"] and out["passed"] == out["total"] and out["total"] >= 30


def test_project_validation_refuses_bad_names_and_paths(tmp_path):
    xb = load_tool()
    d = tmp_path / "p"
    d.mkdir()
    (d / "nova-xbox.json").write_text(json.dumps({"name": "bad name!", "version": "1.0.0"}))
    with pytest.raises(xb.ProjectError):
        xb.load_project(d)
    (d / "nova-xbox.json").write_text(json.dumps({"name": "Good", "version": "1.0"}))
    with pytest.raises(xb.ProjectError, match="version"):
        xb.load_project(d)
    (d / "nova-xbox.json").write_text(json.dumps({"name": "Good", "version": "1.0.0", "sources": ["../x/*.cpp"]}))
    p = xb.load_project(d)
    with pytest.raises(xb.ProjectError, match="inside the project"):
        xb.files(d, p["sources"])


def test_manifest_is_a_native_xbox_uwp_app():
    xb = load_tool()
    m = xb.manifest({"identity": "Nova.T", "name": "T", "display_name": "T & <x>", "description": "d",
                     "background": "#000000"}, "1.2.3.4")
    assert 'TargetDeviceFamily Name="Windows.Xbox"' in m and 'ProcessorArchitecture="x64"' in m
    assert 'Executable="T.exe"' in m and 'Publisher="CN=NOVA-Xbox-Developer"' in m and "T &amp; &lt;x&gt;" in m
    assert "runFullTrust" not in m and "Windows.FullTrustApplication" not in m


@needs_toolchain
def test_native_build_produces_an_audited_unsigned_package(tmp_path):
    xb = load_tool()
    code, _ = xbox_cli("init", str(tmp_path / "g"))
    code, out = xbox_cli("build", str(tmp_path / "g"), "--build-number", "7", "--out", str(tmp_path / "o"))
    assert code == 0, out.get("log", out)
    assert out["ok"] and out["stage"] == "packaged" and out["version"] == "1.0.0.7" and out["signed"] is False
    assert all(c["ok"] is not False for c in out["shaders"])
    a = out["audit"]
    assert a["ok"] and a["machine"] == "0x8664" and a["appcontainer"] and a["nx"]
    assert "d3d11.dll" in a["dlls"] and not any(d.lower() in ("user32.dll", "kernel32.dll") for d in a["dlls"])
    pkg = Path(out["package"])
    assert pkg.is_file() and hashlib.sha256(pkg.read_bytes()).hexdigest() == out["package_sha256"]
    # the audit catches a binary that would not install or run in an app container
    exe = (tmp_path / "o" / "layout" / "FirstContact.exe").read_bytes()
    pe = int.from_bytes(exe[0x3C:0x40], "little")
    off = pe + 24 + 70
    no_ac = bytearray(exe)
    no_ac[off:off + 2] = (int.from_bytes(exe[off:off + 2], "little") & ~0x1000).to_bytes(2, "little")
    assert "AppContainer flag missing (link with --appcontainer)" in xb.pe_audit(bytes(no_ac))["problems"]
    forbidden = exe.replace(b"d3d11.dll", b"gdi32.dll", 1)
    assert any("gdi32.dll" in p for p in xb.pe_audit(forbidden)["problems"])
    # second build reuses the cached objects
    code, out2 = xbox_cli("build", str(tmp_path / "g"), "--build-number", "8", "--out", str(tmp_path / "o"))
    assert code == 0 and "cached uwp_main.cpp" in out2["log"]


def test_build_reports_a_compile_error_without_a_package(tmp_path):
    if not toolchain_ready() and os.environ.get("NOVA_XBOX_REQUIRED") != "1":
        code, out = xbox_cli("build", str(TEMPLATE), "--out", str(tmp_path / "o"))
        assert code == 2 and out["stage"] == "toolchain" and "llvm-mingw" in out["error"]
        return
    xbox_cli("init", str(tmp_path / "g"))
    (tmp_path / "g" / "src" / "game.cpp").write_text("this is not C++\n")
    code, out = xbox_cli("build", str(tmp_path / "g"), "--out", str(tmp_path / "o"))
    assert code == 1 and out["stage"] == "compile" and not out.get("package")


# ── workflow, ticket type, quality ──────────────────────────────────────────────────────────────────────────────────
def test_xbox_requests_get_the_native_game_workflow_not_a_browser_one():
    w = wfi.classify("Make a racing game I can play on my Xbox Series X with the controller")
    assert w["class"] == "xbox_game" and not w["visual"] and w["operability"] is None
    assert "nova-xbox-game" in w["skills"] and "never a browser game" in w["guidance"]
    assert wfi.classify("Request NOVA-3 · Xbox game. Build it.\n\nA calm puzzle game")["class"] == "xbox_game"
    assert set(wfi.TYPE_LABELS.values()) == set(TYPES) and wfi.TYPE_LABELS[TYPES["xbox"]] == "xbox"
    assert (ROOT / "agent" / "skills" / "nova-xbox-game" / "SKILL.md").is_file()
    assert "nova-xbox-game" in wfi.skill_ids()
    # NOVA's own mandatory criterion: menus work with the controller alone (owner's Xbox, 2026-12-05)
    crit = wfi.operability_criteria(w)
    assert len(crit) == 1 and "focus" in crit[0]["text"] and "D-pad" in crit[0]["text"] and crit[0]["needs"] == []
    skill = (ROOT / "agent" / "skills" / "nova-xbox-game" / "SKILL.md").read_text()
    assert "grab_focus()" in skill and "Input.flush_buffered_events()" in skill


async def test_an_xbox_request_carries_the_controller_menu_criterion(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = (await mgr.create(GAME, "vellur-coder"))["id"]
    q = mgr.quality(tid)
    assert any(c.get("source") == "operability" and "controller alone" in c["text"] and c["level"] == "mandatory"
               for c in q["checklist"]["criteria"])


def xbox_facts(tests_ok=True, build_ok=True, ran=True):
    if not ran:
        return {"ran": False, "unavailable": True, "reason": "nova-xbox is not installed in this agent image"}
    b = {"ok": build_ok, "stage": "packaged" if build_ok else "compile", "compiler": "clang 23", "version": "1.0.0.1",
         "audit": {"ok": True, "dlls": ["d3d11.dll"], "problems": []}, "package_bytes": 1000,
         "error": "" if build_ok else "src/game.cpp failed to compile"}
    return {"ran": True, "project": ".", "package": "G_1.0.0.1_x64.msix" if build_ok else None,
            "tests": {"ok": tests_ok, "ran": True, "passed": 32 if tests_ok else 30, "total": 32, "log": "FAIL walls"},
            "build": b}


def test_judge_uses_native_build_checks_and_skips_the_browser():
    cl = qa.build_checklist("Build a first-person game for the Xbox with a pause menu shown on screen")
    spec = qa.verify_spec(cl, {}, False, xbox={"build_number": 4})
    assert spec["browser"] is False and spec["xbox"] == {"build_number": 4}
    v = qa.judge(cl, {}, {"xbox": xbox_facts()}, "COMPLETE", xbox=True)
    st = {c["id"]: c["status"] for c in v["checks"]}
    assert st == {"xbox_tests": "passed", "xbox_build": "passed", "xbox_audit": "passed", "xbox_package": "passed"}
    assert not v["browser_needed"]
    v = qa.judge(cl, {}, {"xbox": xbox_facts(tests_ok=False)}, "COMPLETE", xbox=True)
    assert v["delivery"] == "failed" and "xbox_tests" in v["failed"] and v["correctable"]
    v = qa.judge(cl, {}, {"xbox": xbox_facts(build_ok=False)}, "COMPLETE", xbox=True)
    assert "xbox_build" in v["failed"] and "xbox_package" not in {c["id"] for c in v["checks"]}
    v = qa.judge({"criteria": [], "needs": cl["needs"]}, {}, {"xbox": xbox_facts(ran=False)}, "COMPLETE", xbox=True)
    assert v["delivery"] == "unverified" and "nova-xbox is not installed" in v["blockers"][0] and not v["correctable"]


# ── controller: build store, signing, relay, delivery states ───────────────────────────────────────────────────────
def unsigned_package(tmp_path, version="1.0.0.1") -> bytes:
    """A real openappx package with NOVA's publisher (the executable is a placeholder, never run)."""
    import sys
    xb = load_tool()
    lay = tmp_path / f"layout-{version}"
    (lay / "Assets").mkdir(parents=True)
    for name, (w, h) in xb.LOGOS.items():
        (lay / "Assets" / name).write_bytes(xb.png(w, h, "#000000", "#ff00ff"))
    (lay / "G.exe").write_bytes(b"placeholder executable for controller tests")
    (lay / "AppxManifest.xml").write_text(xb.manifest({"identity": "Nova.G", "name": "G", "display_name": "G",
                                                       "description": "d", "background": "#000000"}, version))
    out = tmp_path / f"G-{version}.msix"
    p = subprocess.run([sys.executable, "-m", "openappx", "pack", "--root", str(lay), "--out", str(out), "--allow-missing"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return out.read_bytes()


def facts_with_package(data: bytes, version="1.0.0.1"):
    f = xbox_facts()
    f["build"].update(identity="Nova.G", name="G", version=version, package_sha256=hashlib.sha256(data).hexdigest(),
                      app_id="Game")
    return f


GAME = "Build a small native Xbox game: walk around with the controller and open a pause menu."


async def run_xbox_task(mgr, runner, tmp_path, version="1.0.0.1"):
    data = unsigned_package(tmp_path, version)
    runner.xbox_package = data
    runner.verify_facts = lambda spec: {"xbox": facts_with_package(data, version)} if spec.get("xbox") else {}
    tid = (await mgr.create(GAME, "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    return tid


async def test_verified_xbox_task_is_signed_and_stages_stay_separate(agents, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    assert runner.verify_specs[0]["xbox"]["build_number"] == 1 and runner.verify_specs[0]["browser"] is False
    t = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()
    # every verification (the first run and each automatic correction) produces its own build; newest first
    assert t["enabled"] and len(t["builds"]) == len(runner.verify_specs) >= 1
    assert [s["xbox"]["build_number"] for s in runner.verify_specs] == list(range(1, len(runner.verify_specs) + 1))
    b = t["builds"][0]
    st = {s["key"]: s["status"] for s in b["stages"]}
    assert st["native_build"] == "done" and st["package_validated"] == "done" and st["ready"] == "done"
    # compilation and a valid signature never imply anything on the console
    assert st["deployed"] == "unknown" and st["launched"] == "unknown" and st["hardware_verified"] == "unknown"
    assert b["downloadable"] and b["file"] == "G_1.0.0.1_x64.msix"
    pkg = await admin.get(f"/autopilot/api/xbox/builds/{b['id']}/package", headers=ADMIN)
    assert pkg.status_code == 200 and pkg.content[:2] == b"PK"
    from openappx.inspect import inspect_package
    p = tmp_path / "dl.msix"
    p.write_bytes(pkg.content)
    rep = inspect_package(p)
    assert rep["signed"] and not rep["problems"] and rep["identity"]["Publisher"] == "CN=NOVA-Xbox-Developer"
    # the private key stays in the data volume, readable by the controller only
    key = Path(ctrl.env.data_dir) / "xbox" / "signing" / "nova-xbox.pfx"
    assert key.is_file() and (key.stat().st_mode & 0o077) == 0
    status = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert status["state"] == "no_relay" and status["certificate"]["subject"] == "CN=NOVA-Xbox-Developer"
    assert "pfx" not in json.dumps(status).lower() or "nova-xbox.pfx" not in json.dumps(status)
    kinds = [e["data"].get("text", "") for e in mgr.events(tid)]
    assert any("Xbox build #" in k and "Package validated done" in k for k in kinds)


async def relay_pair(admin):
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    r = await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code, "name": "Living room PC"})
    assert r.status_code == 200, r.text
    again = await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code, "name": "x"})
    assert again.status_code == 403            # one use
    return {"Authorization": "Bearer " + r.json()["token"]}


ONLINE = {"version": "1.0", "console": {"reachable": True, "auth": "ok", "pin_ok": True, "identity_ok": True,
                                        "dev_mode": True, "os_version": "10.0.26100.9662", "machine_name": "XBOX"}}


async def test_relay_deploys_launches_and_only_the_owner_confirms_hardware(agents, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    bid = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()["builds"][0]["id"]
    no_console = await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    assert no_console.status_code == 409 and no_console.json()["error"] == "no_console"
    bad = await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "8.8.8.8"})
    assert bad.status_code == 400 and "private" in bad.json()["message"]
    ok = await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134", "port": 11443})
    assert ok.json()["host"] == "192.168.1.134"
    launch_first = await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "launch"})
    assert launch_first.status_code == 409 and launch_first.json()["error"] == "not_deployed"
    job = (await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})).json()
    dup = await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    assert dup.status_code == 409

    assert (await admin.post("/autopilot/api/xbox/relay/poll", json={})).status_code == 401
    assert (await admin.post("/autopilot/api/xbox/relay/poll", json={}, headers={"Authorization": "Bearer nxr_wrong"})).status_code == 401
    relay = await relay_pair(admin)
    # downloading needs a claimed job for that build
    assert (await admin.get(f"/autopilot/api/xbox/relay/builds/{bid}/package", headers=relay)).status_code == 403
    polled = (await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)).json()
    assert [j["id"] for j in polled["jobs"]] == [job["id"]] and polled["jobs"][0]["build"]["app_id"] == "Game"
    assert polled["console"]["host"] == "192.168.1.134" and polled["jobs"][0]["certificate"]["thumbprint"]
    assert (await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)).json()["jobs"] == []   # claimed once
    dl = await admin.get(polled["jobs"][0]["build"]["package_url"], headers=relay)
    assert dl.status_code == 200 and hashlib.sha256(dl.content).hexdigest() == polled["jobs"][0]["build"]["sha256"]
    cer = await admin.get("/autopilot/api/xbox/relay/certificate", headers=relay)
    assert cer.status_code == 200 and hashlib.sha1(cer.content).hexdigest().upper() == polled["jobs"][0]["certificate"]["thumbprint"]
    status = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert status["state"] == "online" and status["diagnostics"]["os_version"] == "10.0.26100.9662"

    r = await admin.post(f"/autopilot/api/xbox/relay/jobs/{job['id']}/result", headers=relay, json={
        "ok": True, "detail": "installed Nova.G_1.0.0.1_x64__abc", "package_full_name": "Nova.G_1.0.0.1_x64__abc",
        "log": "POST /api/app/packagemanager/package\nOPENAPPX_DEVICE_PASSWORD=hunter2 password: hunter2"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert "hunter2" not in r.json()["log"] and "[redacted]" in r.json()["log"]
    b = (await admin.get(f"/autopilot/api/xbox/builds/{bid}", headers=ADMIN)).json()
    st = {s["key"]: s["status"] for s in b["stages"]}
    assert st["deployed"] == "done" and st["launched"] == "unknown"
    early = await admin.post(f"/autopilot/api/xbox/builds/{bid}/confirm", headers=WRITE, json={"stage": "hardware_verified"})
    assert early.status_code == 409

    # launch: Device Portal accepted the start, but the process was not seen running → not launched
    lj = (await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "launch"})).json()
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)
    await admin.post(f"/autopilot/api/xbox/relay/jobs/{lj['id']}/result", headers=relay, json={"ok": True, "running": False})
    st = {s["key"]: s["status"] for s in (await admin.get(f"/autopilot/api/xbox/builds/{bid}", headers=ADMIN)).json()["stages"]}
    assert st["launched"] == "failed"
    lj = (await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "launch"})).json()
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)
    shot = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()
    await admin.post(f"/autopilot/api/xbox/relay/jobs/{lj['id']}/result", headers=relay,
                     json={"ok": True, "running": True, "detail": "started; FirstContact.exe running", "screenshot": shot})
    b = (await admin.get(f"/autopilot/api/xbox/builds/{bid}", headers=ADMIN)).json()
    st = {s["key"]: s["status"] for s in b["stages"]}
    assert st["launched"] == "done" and st["hardware_verified"] == "unknown" and st["owner_accepted"] == "unknown"
    assert (await admin.get(f"/autopilot/api/xbox/jobs/{lj['id']}/screenshot", headers=ADMIN)).content.startswith(b"\x89PNG")
    bad_stage = await admin.post(f"/autopilot/api/xbox/builds/{bid}/confirm", headers=WRITE, json={"stage": "deployed"})
    assert bad_stage.status_code == 400
    r = await admin.post(f"/autopilot/api/xbox/builds/{bid}/confirm", headers=WRITE,
                         json={"stage": "hardware_verified", "note": "plays on the TV, rumble works"})
    st = {s["key"]: s for s in r.json()["stages"]}
    assert st["hardware_verified"]["status"] == "done" and st["hardware_verified"]["by"] == "owner"
    # relay endpoints never accept the dashboard session instead of the relay token
    assert (await admin.post(f"/autopilot/api/xbox/relay/jobs/{lj['id']}/result", headers=ADMIN, json={"ok": True})).status_code == 401


async def test_jobs_expire_without_retry_and_relay_states_are_reported(agents, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    bid = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()["builds"][0]["id"]
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134"})
    relay = await relay_pair(admin)
    off = dict(ONLINE, console={"reachable": False, "detail": "connection timed out (console off or Retail Mode?)"})
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=off)
    s = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert s["state"] == "unreachable" and "Retail" in s["why"]
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=dict(ONLINE, console={"reachable": True, "auth": "required"}))
    assert (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()["state"] == "awaiting_auth"
    job = (await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})).json()
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)
    xb = mgr.xbox
    ctrl.db.x("UPDATE xbox_jobs SET claimed=? WHERE id=?", (time.time() - 3600, job["id"]))
    ctrl.db.x("UPDATE xbox_relays SET last_seen=?", (time.time() - 600,))
    s = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert s["state"] == "relay_offline"
    b = xb.build(bid)
    assert b["jobs"][0]["status"] == "expired" and "not retried" in b["jobs"][0]["detail"]
    assert {x["key"]: x["status"] for x in b["stages"]}["deployed"] == "failed" and b["downloadable"]   # build kept
    assert (await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json=ONLINE)).json()["jobs"] == []


async def test_pairing_code_is_burned_after_repeated_wrong_guesses(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    for _ in range(10):
        assert (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": "AAAA-BBBB-CCCC"})).status_code == 403
    assert (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code})).status_code == 403
    assert (await admin.post("/autopilot/api/xbox/pairing")).status_code in (401, 403)     # owner only


async def test_non_xbox_tasks_get_no_native_build(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    runner.verify_facts = lambda spec: {}
    tid = (await mgr.create("Add a health endpoint and tests to the API", "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert "xbox" not in runner.verify_specs[0]
    r = await admin.post(f"/autopilot/api/xbox/tasks/{tid}/build", headers=WRITE)
    assert r.status_code == 400


async def test_console_address_comes_from_the_relay_when_not_saved(agents):
    """Paired before saving the address in NOVA: the relay's (private) address fills it; a public one never does."""
    ctrl, router, mgr, runner, gh, admin = agents()
    auth = await relay_pair(admin)
    public = {"console": dict(ONLINE["console"], address="8.8.8.8:11443")}
    assert (await admin.post("/autopilot/api/xbox/relay/poll", json=public, headers=auth)).status_code == 200
    assert (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()["console"]["host"] == ""
    home = {"console": dict(ONLINE["console"], address="192.168.1.134:11443")}
    assert (await admin.post("/autopilot/api/xbox/relay/poll", json=home, headers=auth)).status_code == 200
    st = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert st["console"]["host"] == "192.168.1.134" and st["console"]["port"] == 11443 and st["state"] == "online"
    other = {"console": dict(ONLINE["console"], address="192.168.1.200:11443")}
    await admin.post("/autopilot/api/xbox/relay/poll", json=other, headers=auth)
    assert (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()["console"]["host"] == "192.168.1.134"   # never overwritten


async def test_an_old_relay_cannot_trust_a_new_console_certificate(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134"})
    relay = await relay_pair(admin)
    fp = "ab" * 32
    changed = {"reachable": True, "pin_ok": False, "fingerprint": fp, "detail": "the Device Portal certificate changed"}
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json={"version": "1.0.1", "console": changed})
    st = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert st["state"] == "certificate_changed" and st["certificate_trust"]["possible"] is False
    assert "xbox-relay.ps1" in st["certificate_trust"]["reason"]
    r = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": fp})
    assert r.status_code == 409 and r.json()["error"] == "relay_update"
    assert (await admin.post("/autopilot/api/xbox/console/trust-certificate", json={"fingerprint": fp})).status_code in (401, 403)
    # a relay that reports garbage as a fingerprint gets no trust button
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json={"version": "1.1.0", "console": dict(changed, fingerprint="x")})
    st = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert st["certificate_trust"]["possible"] is False and st["certificate_trust"]["fingerprint"] == ""
    await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json={"version": "1.1.0", "console": changed})
    r = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": fp})
    assert r.status_code == 200
    job = (await admin.post("/autopilot/api/xbox/relay/poll", headers=relay, json={"version": "1.1.0", "console": changed})).json()["jobs"]
    assert job == [{"id": r.json()["id"], "action": "trust_certificate", "console": job[0]["console"], "fingerprint": fp}]


async def test_signing_out_of_memory_fails_the_build_not_the_controller(agents, tmp_path, monkeypatch):
    """Incident 2026-12-05: signing a 16 MB Godot package inside the 256 MB controller killed it, and every restart
    verified (and signed) again. Signing now runs in a child process that is the first to go when memory runs out."""
    import app.xbox as xbox_mod
    killer = tmp_path / "oom_signer.py"
    killer.write_text("import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n")
    monkeypatch.setattr(xbox_mod, "SIGNER", killer)
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    b = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()["builds"][0]
    st = {s["key"]: s for s in b["stages"]}
    assert st["package_validated"]["status"] == "failed" and "ran out of memory" in st["package_validated"]["detail"]
    assert st["ready"]["status"] == "unknown" and not b["downloadable"]
    assert (await admin.get("/autopilot/api/xbox", headers=ADMIN)).status_code == 200


def test_signer_process_signs_and_volunteers_for_the_oom_killer(tmp_path):
    from openappx.sign.signer import make_test_certificate
    src = tmp_path / "u.msix"
    src.write_bytes(unsigned_package(tmp_path, "1.0.0.3"))
    make_test_certificate("CN=NOVA-Xbox-Developer", tmp_path / "k.pfx", tmp_path / "k.cer")
    signer = Path(__file__).resolve().parents[1] / "app" / "xbox_sign.py"
    out = subprocess.run([sys.executable, str(signer), str(src), str(tmp_path / "k.pfx"), str(tmp_path / "s.msix")],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert res["ok"] and res["signed"] and res["identity"]["Publisher"] == "CN=NOVA-Xbox-Developer"
    assert 'oom_score_adj").write_text("1000")' in signer.read_text()


async def test_verification_interrupted_by_restarts_is_not_repeated_forever(agents, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    calls = len(runner.verify_specs)
    # two verifications of run 7 were already started and never finished (the controller restarted each time)
    ctrl.db.kv_set(f"task_verifying_{tid}", {"run": 7, "n": 2})
    report = {"final_text": "", "claim": "", "outcome": "completed"}
    await mgr._verify(tid, 7, report)
    assert len(runner.verify_specs) == calls                     # not verified (or signed) a third time
    assert report["quality"]["delivery"] == "unverified"
    assert "restarted 2 times" in report["quality"]["blockers"][0]
    # one interrupted attempt: verified again, and the counter is cleared once verification finishes
    ctrl.db.kv_set(f"task_verifying_{tid}", {"run": 8, "n": 1})
    await mgr._verify(tid, 8, {"final_text": "", "claim": "", "outcome": "completed"})
    assert len(runner.verify_specs) == calls + 1 and not ctrl.db.kv_get(f"task_verifying_{tid}")
