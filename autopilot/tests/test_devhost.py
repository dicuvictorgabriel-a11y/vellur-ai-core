"""Game Studio native development host (app/devhost.py): fails closed until the owner authorises it and a paired relay
reports the Unity module ready; fixed actions go through the relay job queue; agent changes reach the PC only as an
approved nova-dev commit (no GitHub Actions run); compile errors go back to the same agent session. GitHub and the
relay are faked; the relay's own module is tested with real git processes in test_unity_host.py."""
import json

import pytest

from test_gamestudio import WRITE, studio  # noqa: F401 — fixture
from test_xbox import relay_pair

ADMIN = {"X-Vellur-Admin": "s" * 32}
U = "/autopilot/api/studio"
READY = {"version": "1.3.0", "console": {"reachable": False}, "unity": {
    "enabled": True, "refusal": "", "uloop": "3.38.1", "root": "NovaUnity",
    "projects": {"o/game": {"present": True, "library": True, "editor": "Ready"}}}}


async def project(client):
    r = await client.post(U + "/projects", headers=WRITE, json={"name": "Game", "repo": "o/game", "branch": "main"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def test_host_fails_closed_until_authorised_and_the_pc_reports_ready(studio):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    st = (await client.get(U + "/host", headers=ADMIN)).json()
    assert st["state"] == "off" and not st["authorized"]
    r = await client.post(f"{U}/projects/{pid}/host/compile", headers=WRITE)
    assert r.status_code == 409 and "unavailable" in r.json()["message"]
    assert (await client.put(U + "/host", json={"on": True})).status_code in (401, 403)       # owner + CSRF only
    assert (await client.put(U + "/host", headers=WRITE, json={"on": True})).json()["state"] == "no_relay"
    relay = await relay_pair(client)
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={"version": "1.2.0", "console": {}})
    st = (await client.get(U + "/host", headers=ADMIN)).json()
    assert st["state"] == "not_enabled" and "too old" in st["reason"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={**READY, "unity": {
        "enabled": True, "refusal": "the relay runs as administrator: run it as a standard Windows user"}})
    assert "administrator" in (await client.get(U + "/host", headers=ADMIN)).json()["reason"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={**READY, "unity": {**READY["unity"], "uloop": ""}})
    assert (await client.get(U + "/host", headers=ADMIN)).json()["state"] == "no_uloop"
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)
    ph = (await client.get(f"{U}/projects/{pid}/host", headers=ADMIN)).json()
    assert ph["status"]["state"] == "ready" and ph["checkout"] == {"present": True, "library": True, "editor": "Ready", "scenes": [], "playing": False, "link": False}
    assert (await client.put(U + "/host", headers=WRITE, json={"on": False})).json()["state"] == "off"


async def test_actions_are_fixed_jobs_and_results_are_kept_clean(studio):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    svc.set_protection(pid, {"categories": ["materials"], "paths": []})
    await client.put(U + "/host", headers=WRITE, json={"on": True})
    relay = await relay_pair(client)
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)
    assert (await client.post(f"{U}/projects/{pid}/host/rm-rf", headers=WRITE)).status_code == 400
    job = (await client.post(f"{U}/projects/{pid}/host/compile", headers=WRITE)).json()
    assert job["action"] == "unity_compile" and job["status"] == "queued"
    assert (await client.post(f"{U}/projects/{pid}/host/compile", headers=WRITE)).status_code == 409    # deduplicated
    await client.post(f"{U}/projects/{pid}/host/checkpoint", headers=WRITE)
    jobs = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)).json()["jobs"]
    by = {j["action"]: j for j in jobs}
    assert by["unity_compile"]["unity"] == {"repo": "o/game", "branch": "main"}          # no project id, no credentials
    assert "Assets/Resources/nova-studio.json" in by["unity_checkpoint"]["unity"]["protected"]
    assert any(g.endswith(".mat") for g in by["unity_checkpoint"]["unity"]["protected"])
    res = {"ok": False, "detail": "2 error(s) in 3.2 s", "unity": {"seconds": 3.2, "evil": "x", "messages": [
        {"severity": "error", "file": "Assets/Scripts/Boat.cs", "line": 12, "message": "CS1002: ; expected token=ghp_" + "a" * 36},
        {"severity": "warning", "file": "Assets/A.cs", "line": "x", "message": "w"}]}}
    out = (await client.post(f"/autopilot/api/xbox/relay/jobs/{by['unity_compile']['id']}/result", headers=relay, json=res)).json()
    assert out["unity"]["seconds"] == 3.2 and "evil" not in out["unity"] and out["unity"]["messages"][1]["line"] is None
    assert "ghp_" + "a" * 36 not in json.dumps(out)
    ph = (await client.get(f"{U}/projects/{pid}/host", headers=ADMIN)).json()
    assert ph["jobs"][-1]["action"] == "unity_compile" and ph["metrics"]["compile"] == [] and ph["metrics"]["ci_runs_avoided"] == 0
    ok = {"ok": True, "detail": "compiled in 1.5 s, no errors", "unity": {"seconds": 1.5, "messages": []}}
    job2 = (await client.post(f"{U}/projects/{pid}/host/compile", headers=WRITE)).json()
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)
    await client.post(f"/autopilot/api/xbox/relay/jobs/{job2['id']}/result", headers=relay, json=ok)
    m = (await client.get(f"{U}/projects/{pid}/host", headers=ADMIN)).json()["metrics"]
    assert m["compile"][0]["seconds"] == 1.5 and m["ci_runs_avoided"] == 1


async def test_agent_change_goes_to_the_pc_as_an_approved_commit_and_errors_return_to_the_session(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    await client.put(U + "/host", headers=WRITE, json={"on": True})
    relay = await relay_pair(client)
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)
    monkeypatch.setattr(mgr, "task", lambda tid: {"id": tid, "repo": "o/game", "base": "main"} if tid == 5 else None)

    async def files(tid):
        return [{"path": "Assets/Scripts/Boat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    sent = []

    async def message(tid, text, **k):
        sent.append((tid, text))
    monkeypatch.setattr(mgr, "message", message)
    job = (await client.post(f"{U}/projects/{pid}/host/try", headers=WRITE, json={"task_id": 5})).json()
    assert job["action"] == "unity_try", job
    sha = gh.repos["o/game"]["refs"]["nova-dev/task-5"]
    assert gh.files("o/game", sha)["Assets/Scripts/Boat.cs"] == b"// new"
    assert not any(b.startswith("nova-ci/") for b in gh.repos["o/game"]["refs"])          # no Actions build started
    polled = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)).json()["jobs"][0]
    assert polled["unity"] == {"repo": "o/game", "branch": "main", "ref": "nova-dev/task-5", "sha": sha, "task_id": 5}
    assert (await client.post(f"{U}/projects/{pid}/host/jobs/{job['id']}/send", headers=WRITE)).status_code == 404   # not finished
    await client.post(f"/autopilot/api/xbox/relay/jobs/{job['id']}/result", headers=relay, json={
        "ok": False, "detail": "1 error(s)", "unity": {"seconds": 4.0, "sync_seconds": 1.0, "sha": sha, "messages": [
            {"severity": "error", "file": "Assets/Scripts/Boat.cs", "line": 3, "message": "CS0103: The name 'speed' does not exist"}]}})
    r = (await client.post(f"{U}/projects/{pid}/host/jobs/{job['id']}/send", headers=WRITE)).json()
    assert r == {"sent": 1, "task_id": 5}
    assert sent[0][0] == 5 and "Boat.cs:3 CS0103" in sent[0][1] and sha[:10] in sent[0][1]
    assert (await client.post(f"{U}/projects/{pid}/host/try", headers=WRITE, json={"task_id": 6})).status_code == 404


async def test_protected_agent_change_never_reaches_the_pc(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    await client.put(U + "/host", headers=WRITE, json={"on": True})
    relay = await relay_pair(client)
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY)
    monkeypatch.setattr(mgr, "task", lambda tid: {"id": tid, "repo": "o/game", "base": "main"})

    async def files(tid):
        return [{"path": "Assets/Resources/nova-studio.json", "content_b64": "e30="}], None
    monkeypatch.setattr(mgr, "task_files", files)

    def guard(tid, paths):
        from app.agent import AgentError
        if any(p.endswith("nova-studio.json") for p in paths):
            raise AgentError("protected", "protected", 423)
    monkeypatch.setattr(mgr, "studio_guard", guard)
    r = await client.post(f"{U}/projects/{pid}/host/try", headers=WRITE, json={"task_id": 9})
    assert r.status_code == 423 and "nova-dev/task-9" not in gh.repos["o/game"]["refs"]


async def test_build_cancel_stops_waiting_and_cancels_the_github_run(studio):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    assert (await client.post(f"{U}/projects/{pid}/builds/cancel", headers=WRITE)).status_code == 409
    import time as _t
    ctrl.db.x("INSERT INTO gs_builds(project_id,target,status,created,updated) VALUES(?,?,?,?,?)", (pid, "web", "running", _t.time(), _t.time()))
    r = (await client.post(f"{U}/projects/{pid}/builds/cancel", headers=WRITE)).json()
    assert r["cancelled"] == 1 and r["builds"][0]["status"] == "cancelled"


@pytest.mark.parametrize("bad", ["../x", "o/game; rm -rf /"])
def test_host_actions_reject_bad_names(bad):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("nuh", Path(__file__).resolve().parents[1] / "app/static/xbox-relay/nova_unity_host.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    h = m.UnityHost({"unity_host": {"enabled": True, "root": "/tmp/nova-unity-root-test"}}, run=lambda *a, **k: None)
    h.refusal = lambda: ""
    assert h.run("unity_compile", {"repo": bad, "branch": "main"})["ok"] is False
    assert h.run("unity_shell", {"repo": "o/game"})["detail"].startswith("unknown")
