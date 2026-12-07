"""Game Studio Live Director (app/director.py): captures and recordings through the native development host, stored
media checked by signature, a timeline, notes that reach the agent (waiting while it runs, sent when the run ends),
automatic captures after an agent run only with the owner's switch, and the agent's own capture endpoint (runner secret,
owner switch, rate limit). GitHub, the agent runner and the relay are faked; the relay module itself is tested with
real git and a fake uloop in test_unity_host.py. Nothing here proves anything about the owner's real Unity Editor."""
import base64
import json
import time

from test_devhost import ADMIN, READY, U, project
from test_gamestudio import WRITE, studio  # noqa: F401 — fixture
from test_xbox import relay_pair

READY14 = {**READY, "version": "1.4.0", "unity": {**READY["unity"], "projects": {"o/game": {
    "present": True, "library": True, "editor": "Ready", "scenes": ["Assets/Scenes/Island.unity", "../x.unity"]}}}}
PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"
MP4 = b"\0\0\0\x18ftypmp42" + b"\0" * 32
RUNNER = {"X-Runner-Secret": "r" * 32}


async def ready_host(client, version=READY14):
    await client.put(U + "/host", headers=WRITE, json={"on": True})
    relay = await relay_pair(client)
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=version)
    return relay


def link_task(ctrl, pid, tid, state="running", ended=None):
    db = ctrl.db
    now = time.time()
    if not db.one("SELECT id FROM tasks WHERE id=?", (tid,)):
        db.x("INSERT INTO tasks(id,created,updated,state,repo,base,model,prompt,started,ended) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (tid, now, now, state, "o/game", "main", "vellur-coder", "make it pretty", now, ended))
        k = db.x("INSERT INTO tickets(title,type,repo,base,status,created,updated,options) VALUES(?,?,?,?,?,?,?,?)",
                 ("Game: water", "xbox", "o/game", "main", "in_progress", now, now, json.dumps({"studio": {"project_id": pid}}))).lastrowid
        db.x("INSERT INTO ticket_runs(ticket_id,task_id,created) VALUES(?,?,?)", (k, tid, now))
    else:
        db.x("UPDATE tasks SET state=?, ended=? WHERE id=?", (state, ended, tid))


async def finish_job(client, relay, jid, body):
    r = await client.post(f"/autopilot/api/xbox/relay/jobs/{jid}/result", headers=relay, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_capture_record_and_timeline_with_checked_media(studio):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    assert (await client.post(f"{U}/projects/{pid}/director/capture", headers=WRITE, json={})).status_code == 409   # fails closed
    relay = await ready_host(client, {**READY14, "version": "1.3.0"})
    r = await client.post(f"{U}/projects/{pid}/director/capture", headers=WRITE, json={})
    assert r.status_code == 409 and "new home relay" in r.json()["message"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)
    view = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()
    assert view["scenes"] == ["Assets/Scenes/Island.unity"] and view["settings"]["auto"] is False and view["settings"]["agent"] is False
    s = (await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"scene": "Assets/Scenes/Island.unity", "record_seconds": 99})).json()
    assert s["scene"] == "Assets/Scenes/Island.unity" and s["record_seconds"] == 20
    assert (await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"scene": "../../etc/passwd"})).status_code == 400
    cap = (await client.post(f"{U}/projects/{pid}/director/capture", headers=WRITE, json={"play": True})).json()
    rec = (await client.post(f"{U}/projects/{pid}/director/record", headers=WRITE)).json()
    jobs = {j["action"]: j for j in (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)).json()["jobs"]}
    assert jobs["unity_capture"]["unity"] == {"repo": "o/game", "branch": "main", "views": ["game", "scene"], "play": True,
                                              "settle": 3, "scene": "Assets/Scenes/Island.unity"}
    assert jobs["unity_record"]["unity"]["seconds"] == 20
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    out = await finish_job(client, relay, cap["id"], {"ok": True, "detail": "captured game, scene", "captures": [
        {"view": "game", "png": b64(PNG)}, {"view": "scene", "png": b64(b"GIF89a not a png")}, {"view": "game", "png": b64(PNG)}]})
    assert out["captures"] == ["game"] and out["screenshot"] is True                   # the fake "PNG" was refused
    await finish_job(client, relay, rec["id"], {"ok": True, "detail": "recorded", "video": {"mime": "video/mp4", "data": b64(MP4)}})
    g = await client.get(f"/autopilot/api/xbox/jobs/{cap['id']}/capture/game", headers=ADMIN)
    assert g.status_code == 200 and g.content == PNG
    assert (await client.get(f"/autopilot/api/xbox/jobs/{cap['id']}/capture/scene", headers=ADMIN)).status_code == 404
    v = await client.get(f"/autopilot/api/xbox/jobs/{rec['id']}/video", headers=ADMIN)
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4" and v.content == MP4
    assert (await client.get(f"/autopilot/api/xbox/jobs/{rec['id']}/video")).status_code in (401, 403)        # owner only
    tl = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()["timeline"]
    assert [(e["action"], e["captures"], e["video"]) for e in tl] == [("unity_record", [], "video/mp4"), ("unity_capture", ["game"], None)]


async def test_notes_wait_while_the_agent_runs_and_go_with_the_capture_when_it_ends(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client)
    assert (await client.post(f"{U}/projects/{pid}/director/notes", headers=WRITE, json={"text": "bigger waves"})).status_code == 409
    link_task(ctrl, pid, 41)
    cap = (await client.post(f"{U}/projects/{pid}/director/capture", headers=WRITE, json={})).json()
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)
    await finish_job(client, relay, cap["id"], {"ok": True, "captures": [{"view": "game", "png": base64.b64encode(PNG).decode()}]})
    sent = []

    async def message(tid, text, **k):
        sent.append((tid, text, k.get("attachments")))
    monkeypatch.setattr(mgr, "message", message)
    r = (await client.post(f"{U}/projects/{pid}/director/notes", headers=WRITE, json={
        "text": "the boat is too dark", "job_id": cap["id"], "view": "game", "x": 0.25, "y": 0.5})).json()
    assert r["waiting"] and not sent                                                  # the agent is still working
    notes = (await client.get("/autopilot/api/agent/director/notes?task_id=41", headers=RUNNER)).json()["notes"]
    assert notes[0]["text"] == "the boat is too dark" and notes[0]["x"] == 0.25 and notes[0]["job_id"] == cap["id"]
    assert (await client.get("/autopilot/api/agent/director/notes?task_id=41")).status_code == 401           # runner secret
    shot = await client.get(f"/autopilot/api/agent/director/jobs/{cap['id']}/capture/game?task_id=41", headers=RUNNER)
    assert shot.status_code == 200 and shot.content == PNG
    await client.post(f"{U}/projects/{pid}/director/notes", headers=WRITE, json={"text": "and slower camera", "job_id": cap["id"], "view": "game"})
    link_task(ctrl, pid, 41, state="done", ended=time.time())
    await svc.director.tick(force=True)
    assert len(sent) == 1 and sent[0][0] == 41 and "slower camera" in sent[0][1] and "the boat is too dark" not in sent[0][1]
    assert sent[0][2] and len(sent[0][2]) == 1                                        # the pinned capture is attached
    assert ctrl.db.one("SELECT status FROM gs_notes WHERE text='and slower camera'")["status"] == "sent"


async def test_automatic_capture_after_an_agent_run_only_when_switched_on(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client)
    link_task(ctrl, pid, 50, state="done", ended=time.time() - 100)                  # finished before the switch: ignored

    async def files(tid):
        return [{"path": "Assets/Scripts/Boat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    link_task(ctrl, pid, 51, state="done", ended=time.time())
    await svc.director.tick(force=True)
    assert "nova-dev/task-51" not in gh.repos["o/game"]["refs"]                       # off by default
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"auto": True})
    await svc.director.tick(force=True)
    assert "nova-dev/task-50" not in gh.repos["o/game"]["refs"]                       # only runs that end from now on
    link_task(ctrl, pid, 52, state="running")
    await svc.director.tick(force=True)
    link_task(ctrl, pid, 52, state="done", ended=time.time())
    await svc.director.tick(force=True)
    assert "nova-dev/task-52" in gh.repos["o/game"]["refs"]
    job = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)).json()["jobs"][0]
    assert job["action"] == "unity_try" and job["unity"]["capture"] is True and job["unity"]["by"] == "auto"
    await svc.director.tick(force=True)                                               # once per run, never repeated
    assert len([j for j in ctrl.db.all("SELECT * FROM xbox_jobs WHERE action='unity_try'")]) == 1


async def test_agent_capture_needs_the_owner_switch_and_is_rate_limited(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client)
    link_task(ctrl, pid, 60)

    async def files(tid):
        return [{"path": "Assets/Scripts/Boat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    assert (await client.post("/autopilot/api/agent/director/capture", json={"task_id": 60})).status_code == 401
    r = await client.post("/autopilot/api/agent/director/capture", headers=RUNNER, json={"task_id": 60})
    assert r.status_code == 403 and "not allowed" in r.json()["message"]
    assert "nova-director" not in svc.request_prompt(pid, "make waves")
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"agent": True})
    assert "nova-director capture" in svc.request_prompt(pid, "make waves")
    job = (await client.post("/autopilot/api/agent/director/capture", headers=RUNNER, json={"task_id": 60})).json()
    assert job["action"] == "unity_try" and job["params"]["by"] == "agent"
    polled = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)).json()["jobs"][0]
    await finish_job(client, relay, polled["id"], {"ok": False, "detail": "1 error(s)", "unity": {"messages": [
        {"severity": "error", "file": "Assets/Scripts/Boat.cs", "line": 1, "message": "CS1002"}]}})
    st = (await client.get(f"/autopilot/api/agent/director/jobs/{job['id']}?task_id=60", headers=RUNNER)).json()
    assert st["status"] == "failed" and st["unity"]["messages"][0]["message"] == "CS1002"
    assert (await client.get(f"/autopilot/api/agent/director/jobs/{job['id']}?task_id=999", headers=RUNNER)).status_code == 404
    for _ in range(5):
        ctrl.db.x("INSERT INTO xbox_jobs(build_id,action,status,created,params) VALUES(NULL,'unity_try','done',?,?)",
                  (time.time(), json.dumps({"project_id": pid, "task_id": 60, "by": "agent"})))
    r = await client.post("/autopilot/api/agent/director/capture", headers=RUNNER, json={"task_id": 60})
    assert r.status_code == 429


PLAYING = {**READY14, "version": "1.5.0", "unity": {**READY14["unity"], "projects": {"o/game": {
    "present": True, "library": True, "editor": "Ready", "scenes": [], "playing": True, "link": True}}}}
TUNABLES = [{"id": "Main:/Boat", "key": "Boat.speed", "object": "Boat", "label": "Speed", "category": "gameplay", "type": "float",
             "min": 0, "max": 20, "value": 10}, {"id": "Main:/Sun", "key": "Light.intensity", "object": "Sun", "label": "Intensity",
                                                  "category": "visual", "type": "float", "min": 0, "max": 100, "value": 1}]


class Model:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    async def handle(self, method, path, q, headers, body, origin):
        self.prompts.append(json.loads(body))

        class R:
            status, stream, headers = 200, None, {}
            content = json.dumps({"choices": [{"message": {"content": json.dumps(self.answer)}}]}).encode()
        return R()


async def answer_live(client, relay, reply):
    """Play the relay: wait for the next live job and answer it like the Editor link would."""
    import asyncio
    for _ in range(80):
        jobs = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=PLAYING)).json()
        live = [j for j in jobs["jobs"] if j["action"] == "unity_live"]
        if live:
            assert jobs["poll_interval"] == 2                                          # fast while live
            await finish_job(client, relay, live[0]["id"], {"ok": True, "detail": "live", "live": reply(live[0]["unity"]["cmds"])})
            return live[0]["unity"]["cmds"]
        await asyncio.sleep(0.05)
    raise AssertionError("no live job")


async def test_live_change_while_playing_then_keep_and_undo(studio, monkeypatch):  # noqa: F811
    import asyncio
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client, {**PLAYING, "version": "1.4.0"})
    r = await client.post(f"{U}/projects/{pid}/director/live", headers=WRITE, json={"text": "faster boat"})
    assert r.status_code == 409 and "new home relay" in r.json()["message"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={**READY14, "version": "1.5.0"})
    r = await client.post(f"{U}/projects/{pid}/director/live", headers=WRITE, json={"text": "faster boat"})
    assert r.status_code == 409 and "press Play" in r.json()["message"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=PLAYING)
    model = Model({"changes": [{"i": 0, "value": 99}, {"i": 7, "value": 1}, {"i": 1, "value": "bright"}], "say": "Faster boat."})
    monkeypatch.setattr(mgr, "router", model)
    call = asyncio.create_task(client.post(f"{U}/projects/{pid}/director/live", headers=WRITE, json={"text": "faster boat"}))
    assert await answer_live(client, relay, lambda c: [{"ok": True, "result": TUNABLES}]) == [{"cmd": "tunables", "args": []}]
    cmds = await answer_live(client, relay, lambda c: [{"ok": True, "result": {"previous": 10, "value": c[0]["args"][2]}}])
    assert cmds == [{"cmd": "set", "args": ["Main:/Boat", "Boat.speed", 20.0]}]           # clamped; bad index/value dropped
    entry = (await call).json()
    assert entry["say"] == "Faster boat." and entry["changes"][0] | {} == {**entry["changes"][0], "before": 10, "after": 20.0, "ok": True}
    assert "Boat.speed" in model.prompts[0]["messages"][1]["content"] and model.prompts[0]["model"] == "vellur-chat"
    kept = (await client.post(f"{U}/projects/{pid}/director/live/0/keep", headers=WRITE)).json()
    assert kept["kept"] == 1 and kept["project"]["state"]["objects"]["Main:/Boat"]["props"]["Boat.speed"] == 20.0
    call = asyncio.create_task(client.post(f"{U}/projects/{pid}/director/live/0/undo", headers=WRITE))
    cmds = await answer_live(client, relay, lambda c: [{"ok": True, "result": {"previous": 20, "value": 10}}])
    assert cmds == [{"cmd": "set", "args": ["Main:/Boat", "Boat.speed", 10]}] and (await call).json()["undone"] == 1
    view = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()
    assert view["live"][0]["kept"] and view["live"][0]["undone"] and view["checkout"]["playing"]


async def test_automatic_and_agent_captures_wait_while_the_owner_plays(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client, PLAYING)
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"auto": True, "agent": True})

    async def files(tid):
        return [{"path": "Assets/Scripts/Boat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    link_task(ctrl, pid, 70, state="running")
    await svc.director.tick(force=True)
    link_task(ctrl, pid, 70, state="done", ended=time.time())
    await svc.director.tick(force=True)
    assert "nova-dev/task-70" not in gh.repos["o/game"]["refs"]                       # waits while the owner plays
    r = await client.post("/autopilot/api/agent/director/capture", headers=RUNNER, json={"task_id": 70})
    assert r.status_code == 409 and "playing" in r.json()["message"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY14)   # the owner pressed Stop
    await svc.director.tick(force=True)
    assert "nova-dev/task-70" in gh.repos["o/game"]["refs"]                           # then it happens


async def test_start_game_and_close_unity_are_one_button_each(studio):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client)                                           # relay 1.4.0: too old
    r = await client.post(f"{U}/projects/{pid}/director/start", headers=WRITE)
    assert r.status_code == 409 and "new home relay" in r.json()["message"]
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={**READY14, "version": "1.5.0"})
    assert (await client.post(f"{U}/projects/{pid}/director/start")).status_code in (401, 403)      # owner + CSRF only
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"scene": "Assets/Scenes/Island.unity", "fill": False})
    job = (await client.post(f"{U}/projects/{pid}/director/start", headers=WRITE)).json()
    row = ctrl.db.one("SELECT action, params FROM xbox_jobs WHERE id=?", (job["id"],))
    params = json.loads(row["params"])
    assert row["action"] == "unity_start" and params["scene"] == "Assets/Scenes/Island.unity" and params["maximize"] is False
    view = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()
    assert view["control"]["action"] == "unity_start" and view["control"]["status"] == "queued" and not view["settings"]["fill"]
    poll = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json={**READY14, "version": "1.5.0"})).json()
    assert poll["poll_interval"] == 2                                          # the relay answers within seconds
    await finish_job(client, relay, job["id"], {"ok": False, "detail": "Unity is open but did not start the game"})
    view = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()
    assert view["control"]["ok"] is False and "did not start" in view["control"]["detail"]
    job = (await client.post(f"{U}/projects/{pid}/director/close", headers=WRITE)).json()
    assert ctrl.db.one("SELECT action FROM xbox_jobs WHERE id=?", (job["id"],))["action"] == "unity_close"


READY16 = {**READY14, "version": "1.6.0"}


async def test_agent_playtest_in_the_owner_s_editor_returns_tests_metrics_and_captures(studio, monkeypatch):  # noqa: F811
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client)
    link_task(ctrl, pid, 61)

    async def files(tid):
        return [{"path": "Assets/Game/Combat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    body = {"task_id": 61, "filter": "^Impact\\.Tests\\.", "modes": ["PlayMode"]}
    assert (await client.post("/autopilot/api/agent/director/playtest", json=body)).status_code == 401
    assert (await client.post("/autopilot/api/agent/director/playtest", headers=RUNNER, json=body)).status_code == 403
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"agent": True})
    r = await client.post("/autopilot/api/agent/director/playtest", headers=RUNNER, json=body)
    assert r.status_code == 409 and "new home relay" in r.json()["message"]               # relay 1.4: too old
    await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY16)
    assert "nova-director playtest" in svc.request_prompt(pid, "make the punch feel heavier")
    bad = await client.post("/autopilot/api/agent/director/playtest", headers=RUNNER, json={**body, "filter": "a;`rm`"})
    assert bad.status_code == 400
    job = (await client.post("/autopilot/api/agent/director/playtest", headers=RUNNER, json=body)).json()
    row = json.loads(ctrl.db.one("SELECT params FROM xbox_jobs WHERE id=?", (job["id"],))["params"])
    assert job["action"] == "unity_playtest" and row["by"] == "playtest" and row["filter_type"] == "regex"
    assert row["modes"] == ["PlayMode"] and row["ref"] == "nova-dev/task-61"
    polled = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY16)).json()["jobs"][0]
    await finish_job(client, relay, polled["id"], {
        "ok": True, "detail": "tested on this PC: PlayMode 3/3", "log": "",
        "unity": {"tests": {"PlayMode": {"Status": "Passed", "TestCount": 3, "PassedCount": 3, "Failed": []}}},
        "metrics": {"version": 1, "metrics": {"frame_ms.p95": 14.5, "combat.hitstop_ms.p50": 80, "bad key!": 1, "x": "text"}},
        "shots": [{"name": "arena", "png": base64.b64encode(PNG).decode()}, {"name": "../evil", "png": base64.b64encode(PNG).decode()},
                  {"name": "fake", "png": base64.b64encode(b"GIF89a").decode()}]})
    st = (await client.get(f"/autopilot/api/agent/director/jobs/{job['id']}?task_id=61", headers=RUNNER)).json()
    assert st["metrics"] == {"frame_ms.p95": 14.5, "combat.hitstop_ms.p50": 80.0} and st["shots"] == ["arena"]
    assert st["unity"]["tests"]["PlayMode"]["PassedCount"] == 3
    shot = await client.get(f"/autopilot/api/agent/director/jobs/{job['id']}/shot/arena?task_id=61", headers=RUNNER)
    assert shot.status_code == 200 and shot.content == PNG
    assert (await client.get(f"/autopilot/api/xbox/jobs/{job['id']}/shot/arena", headers=ADMIN)).content == PNG
    assert (await client.get(f"/autopilot/api/xbox/jobs/{job['id']}/shot/..%2Fevil", headers=ADMIN)).status_code == 404
    view = (await client.get(f"{U}/projects/{pid}/director", headers=ADMIN)).json()
    assert view["playtests"][0]["shots"] == ["arena"] and view["playtests"][0]["by"] == "playtest"
    for _ in range(12):
        ctrl.db.x("INSERT INTO xbox_jobs(build_id,action,status,created,params) VALUES(NULL,'unity_playtest','done',?,?)",
                  (time.time(), json.dumps({"project_id": pid, "task_id": 61, "by": "playtest"})))
    assert (await client.post("/autopilot/api/agent/director/playtest", headers=RUNNER, json=body)).status_code == 429


async def test_nova_verification_playtests_on_the_pc_and_judges_the_game_targets(studio, monkeypatch):  # noqa: F811
    import asyncio
    from app import quality
    ctrl, mgr, gh, runner, client, svc = studio
    pid = await project(client)
    relay = await ready_host(client, READY16)
    link_task(ctrl, pid, 62)

    async def files(tid):
        return [{"path": "Assets/Game/Combat.cs", "content_b64": "Ly8gbmV3"}], None
    monkeypatch.setattr(mgr, "task_files", files)
    monkeypatch.setattr(mgr.unity, "POLL_S", 0.05)
    targets = json.dumps({"targets": {"combat.hitstop_ms.p50": {"min": 50, "max": 120}, "frame_ms.p95": {"max": 16.7},
                                      "npc.stuck": {"max": 0}}, "playtest": {"modes": ["PlayMode"]}})
    xf = {"unity_check": {"ran": True, "ok": True}, "game_targets": targets}
    pc = await mgr.unity.pc_verify(62, xf)
    assert pc == {"ran": False, "required": True, "reason": pc["reason"]} and "not allowed" in pc["reason"]
    assert quality._pc_checks(pc)[0]["status"] == "unavailable"                      # declared targets: never a pass
    assert quality._pc_checks({**pc, "required": False})[0]["status"] == "skipped"
    await client.put(f"{U}/projects/{pid}/director", headers=WRITE, json={"agent": True})

    async def pc_answers(metrics, ok=True, failed=()):
        for _ in range(200):
            jobs = (await client.post("/autopilot/api/xbox/relay/poll", headers=relay, json=READY16)).json()["jobs"]
            if jobs:
                await finish_job(client, relay, jobs[0]["id"], {"ok": ok, "detail": "PlayMode 2/3" if failed else "PlayMode 3/3",
                    "unity": {"tests": {"PlayMode": {"Status": "Failed" if failed else "Passed", "TestCount": 3,
                                                     "PassedCount": 3 - len(failed), "Failed": list(failed)}}},
                    "metrics": {"metrics": metrics}, "log": "NullReferenceException at Combat.cs:12" if failed else ""})
                return jobs[0]
            await asyncio.sleep(0.02)
    t = asyncio.create_task(pc_answers({"combat.hitstop_ms.p50": 30, "frame_ms.p95": 12.0, "physics.nan": 2}))
    pc = await mgr.unity.pc_verify(62, xf)
    job = await t
    assert job["action"] == "unity_playtest" and pc["ran"] and pc["required"]
    checks = {c["id"]: c for c in quality._pc_checks(pc)}
    assert checks["pc_playtest"]["status"] == "passed"
    assert checks["game_targets"]["status"] == "failed"
    det = checks["game_targets"]["detail"]
    assert "combat.hitstop_ms.p50 = 30" in det and "physics.nan = 2" in det and "npc.stuck" in det and "frame_ms" not in det
    t = asyncio.create_task(pc_answers({"combat.hitstop_ms.p50": 80, "frame_ms.p95": 12.0, "npc.stuck": 0}, ok=False,
                                       failed=[{"name": "Impact.Tests.Ragdoll.GetsUp", "message": "stuck 6 s"}]))
    pc = await mgr.unity.pc_verify(62, xf)
    await t
    checks = {c["id"]: c for c in quality._pc_checks(pc)}
    assert checks["pc_playtest"]["status"] == "failed" and "GetsUp" in checks["pc_playtest"]["detail"]
    assert checks["game_targets"]["status"] == "passed"


def test_the_agent_s_target_check_agrees_with_nova_s():
    import importlib.machinery
    import importlib.util
    from pathlib import Path
    from app import gametargets
    path = Path(__file__).resolve().parents[2] / "agent" / "nova-director"
    loader = importlib.machinery.SourceFileLoader("nova_director", str(path))
    spec = importlib.util.spec_from_loader("nova_director", loader)
    cli = importlib.util.module_from_spec(spec)
    loader.exec_module(cli)
    assert cli.DEFAULTS == gametargets.DEFAULTS
    doc = {"targets": {"a.p95": {"max": 10}, "b": {"min": 1}, "c": {"min": 0, "max": 1}, "shot.*.black": {"max": 0.5}}}
    t = gametargets.load(json.dumps(doc))["targets"]
    for m in ({"a.p95": 11, "b": 0, "shot.x.black": 0.6, "physics.nan": None}, {"a.p95": 3, "b": 4, "c": 0.5}, {}):
        assert cli.evaluate(m, t) == gametargets.evaluate(m, t)
