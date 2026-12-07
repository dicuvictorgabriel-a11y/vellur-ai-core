"""NOVA Game Studio controller (app/gamestudio.py, docs/GAME-STUDIO.md): saved-state rules, undo/redo, checkpoints on
GitHub with conflict detection, protection (live edits and agent change sets), Service Desk requests, imports, the
Asset Library. GitHub and the agent workspace are faked; nothing reaches the network."""
import base64
import hashlib
import json
import time

import httpx
import pytest

from app.agent import AgentError, AgentManager
from app.api import build_admin
from app import gamestudio as gs
from app.router import Router

ADMIN = {"X-Vellur-Admin": "s" * 32}
WRITE = {**ADMIN, "X-Vellur-Request": "1", "Origin": "https://ai.example"}
PV = b"m_EditorVersion: 6000.3.10f1\nm_EditorVersionWithRevision: 6000.3.10f1 (e35f0c77bd8e)\n"


class GitRepoFake:
    """A tiny GitHub: blobs, trees (path → bytes), commits, refs, contents, repositories."""

    def __init__(self):
        self.repos = {"o/game": {"refs": {}, "private": True, "default": "main"}}
        self.trees, self.commits, self.blobs = {}, {}, {}
        self.n = 0
        self.calls = []
        self.licence = {"spdx_id": "NOASSERTION", "name": "Other"}
        self.licence_text = "Unity Companion License\nUnity Companion License (“License”) Software Copyright © 2019 Unity Technologies ApS"
        self.seed("o/game", "main", {"ProjectSettings/ProjectVersion.txt": PV,
                                     ".github/workflows/nova-unity.yml": b"name: nova-unity\n",
                                     "Assets/Scenes/Main.unity": b"%YAML"})
        self.repos["Unity-Technologies/BoatAttack"] = {"refs": {}, "private": False, "default": "main"}
        self.seed("Unity-Technologies/BoatAttack", "main", {"ProjectSettings/ProjectVersion.txt": b"m_EditorVersion: 6000.2.0b8\n",
                                                           "Packages/manifest.json": b'{"dependencies": {}}',
                                                           ".gitignore": b"Library/\n"})

    def sha(self, kind):
        self.n += 1
        return hashlib.sha1(f"{kind}{self.n}".encode()).hexdigest()

    def seed(self, repo, branch, files):
        t = self.sha("tree")
        self.trees[t] = dict(files)
        c = self.sha("commit")
        self.commits[c] = {"tree": t, "parents": []}
        self.repos[repo]["refs"][branch] = c
        return c

    def files(self, repo, ref):
        c = self.repos[repo]["refs"].get(ref, ref)
        return self.trees[self.commits[c]["tree"]] if c in self.commits else None

    def put(self, repo, branch, path, data):
        """Someone else (another device) commits to the branch."""
        files = dict(self.files(repo, branch))
        files[path] = data
        t = self.sha("tree")
        self.trees[t] = files
        c = self.sha("commit")
        self.commits[c] = {"tree": t, "parents": [self.repos[repo]["refs"][branch]]}
        self.repos[repo]["refs"][branch] = c

    def handler(self, req: httpx.Request):
        p = req.url.path
        body = json.loads(req.content or b"{}") if req.method in ("POST", "PATCH", "PUT") else {}
        self.calls.append((req.method, p, body))
        if p == "/user/repos" and req.method == "POST":
            full = f"octo/{body['name']}"
            if full in self.repos:
                return httpx.Response(422, json={"message": "name already exists"})
            self.repos[full] = {"refs": {}, "private": body.get("private"), "default": "main"}
            self.seed(full, "main", {"README.md": b"# new\n"})
            return httpx.Response(201, json={"full_name": full, "default_branch": "main", "private": True, "html_url": ""})
        parts = p.strip("/").split("/")
        if parts[0] != "repos" or len(parts) < 3:
            return httpx.Response(404, json={"message": "Not Found"})
        repo = f"{parts[1]}/{parts[2]}"
        if repo not in self.repos:
            return httpx.Response(404, json={"message": "Not Found"})
        rest = parts[3:]
        R = self.repos[repo]
        if not rest:
            if req.method == "PATCH":
                R["default"] = body.get("default_branch", R["default"])
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"full_name": repo, "default_branch": R["default"], "private": R["private"],
                                             "permissions": {"push": repo != "Unity-Technologies/BoatAttack", "pull": True}})
        if rest[0] == "branches":
            b = "/".join(rest[1:])
            if b not in R["refs"]:
                return httpx.Response(404, json={"message": "Branch not found"})
            return httpx.Response(200, json={"name": b, "protected": False, "commit": {"sha": R["refs"][b]}})
        if rest[:2] == ["git", "ref"] and rest[2] == "heads":
            b = "/".join(rest[3:])
            if b not in R["refs"]:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"object": {"sha": R["refs"][b]}})
        if rest[:2] == ["git", "commits"] and len(rest) == 3:
            return httpx.Response(200, json={"tree": {"sha": self.commits[rest[2]]["tree"]}})
        if rest[:2] == ["git", "blobs"] and req.method == "POST":
            s = self.sha("blob")
            self.blobs[s] = base64.b64decode(body["content"])
            return httpx.Response(201, json={"sha": s})
        if rest[:2] == ["git", "trees"]:
            files = dict(self.trees[body["base_tree"]])
            for e in body["tree"]:
                if e["sha"] is None:
                    files.pop(e["path"], None)
                else:
                    files[e["path"]] = self.blobs[e["sha"]]
            t = self.sha("tree")
            self.trees[t] = files
            return httpx.Response(201, json={"sha": t})
        if rest[:2] == ["git", "commits"] and req.method == "POST":
            c = self.sha("commit")
            self.commits[c] = {"tree": body["tree"], "parents": body["parents"]}
            return httpx.Response(201, json={"sha": c})
        if rest[:2] == ["git", "refs"]:
            if req.method == "POST":
                b = body["ref"][len("refs/heads/"):]
                if b in R["refs"]:
                    return httpx.Response(422, json={"message": "Reference already exists"})
                R["refs"][b] = body["sha"]
                return httpx.Response(201, json={})
            b = "/".join(rest[3:])
            if b not in R["refs"]:
                return httpx.Response(422, json={"message": "Reference does not exist"})
            if not body.get("force") and R["refs"][b] not in self.commits[body["sha"]]["parents"] and R["refs"][b] != body["sha"]:
                return httpx.Response(422, json={"message": "Update is not a fast forward"})
            R["refs"][b] = body["sha"]
            return httpx.Response(200, json={})
        if rest[0] == "contents":
            path = "/".join(rest[1:])
            files = self.files(repo, req.url.params.get("ref") or R["default"])
            if files is None or path not in files:
                return httpx.Response(404, json={"message": "Not Found"})
            data = files[path]
            return httpx.Response(200, json={"type": "file", "encoding": "base64", "content": base64.b64encode(data).decode(),
                                             "sha": gs.git_blob_sha(data)})
        if rest[0] == "commits":
            ref = "/".join(rest[1:])
            c = R["refs"].get(ref, ref)
            return httpx.Response(200, json={"sha": c}) if c in self.commits else httpx.Response(404, json={"message": "No commit"})
        if rest[0] == "license":
            return httpx.Response(200, json={"license": self.licence, "path": "LICENSE.md", "sha": "l1", "encoding": "base64",
                                             "content": base64.b64encode(self.licence_text.encode()).decode()})
        if rest[:2] == ["actions", "runs"]:
            return httpx.Response(200, json={"workflow_runs": []})
        if rest[0] == "compare":
            base, head = "/".join(rest[1:]).split("...")
            a, b = self.trees[self.commits[base]["tree"]], self.trees[self.commits[head]["tree"]]
            changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
            return httpx.Response(200, json={"files": [{"filename": k} for k in changed]})
        return httpx.Response(404, json={"message": "Not Found"})


class RunnerFake:
    def __init__(self):
        self.adopt_requests, self.asset_requests = [], []

    def handler(self, req: httpx.Request):
        body = json.loads(req.content or b"{}")
        if req.url.path == "/tools/unity/adopt":
            self.adopt_requests.append(body)
            files = [{"path": p, "content_b64": base64.b64encode(c).decode()} for p, c in
                     ((".github/workflows/nova-unity.yml", b"name: nova-unity\n"), ("nova-xbox.json", b"{}"),
                      ("Assets/Nova/Runtime/NovaId.cs", b"// kit"), ("ProjectSettings/ProjectVersion.txt", PV))]
            return httpx.Response(200, json={"ok": True, "files": files, "editor": "6000.3.10f1", "upgraded_from": "6000.2.0b8"})
        if req.url.path == "/tools/assets/import":
            self.asset_requests.append(body)
            to = body["to"]
            files = [{"path": f"{to}/Palm.fbx", "content_b64": base64.b64encode(b"FBX").decode()},
                     {"path": "assets.lock.json", "content_b64": base64.b64encode(b'{"files": []}').decode()},
                     {"path": "CREDITS.md", "content_b64": base64.b64encode(b"credits").decode()}]
            return httpx.Response(200, json={"ok": True, "files": files, "model": f"{to}/Palm.fbx", "bytes": 3})
        return httpx.Response(404, json={"error": "not found"})


@pytest.fixture
def studio(rig):
    ctrl = rig(agent_runner_url="http://agent:7070", agent_runner_secret="r" * 32)
    ctrl.settings.update({"agent_quality_gate": False, "agent_workflow_intelligence": False})
    router = Router(ctrl, transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    gh, runner = GitRepoFake(), RunnerFake()
    mgr = AgentManager(ctrl, router, runner_transport=httpx.MockTransport(runner.handler),
                       github_transport=httpx.MockTransport(gh.handler), poll_seconds=0.01)
    mgr.set_github_token("github_pat_" + "a" * 30)
    app = build_admin(ctrl, router=router, agent=mgr)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://ai.example")
    return ctrl, mgr, gh, runner, client, app.state.studio


# ── pure rules ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_state_validation_is_strict_and_canonical():
    s = gs.validate_state({"schema": 1, "revision": 3, "objects": {"Main:/Boat": {"t": {"p": [1, 2, 3]}, "props": {"Light.intensity": 2}}},
                           "spawned": [{"id": "studio:1", "asset": "palm"}], "deleted": ["Main:/Rock", "Main:/Rock"]})
    assert s["deleted"] == ["Main:/Rock"] and s["objects"]["Main:/Boat"]["t"] == {"p": [1.0, 2.0, 3.0]}
    assert gs.canonical(s) == gs.canonical(json.loads(gs.canonical(s)))
    for bad in ({"schema": 2}, {"objects": {"x": {"t": {"p": [1, 2]}}}}, {"objects": {"x": {"t": {"p": [1, 2, float("nan")]}}}},
                {"spawned": [{"id": "plain", "asset": "a"}]}, {"spawned": [{"id": "studio:1"}]},
                {"objects": {"x": {"props": {"bad key": 1}}}}):
        with pytest.raises(gs.StudioError):
            gs.validate_state(bad)
    with pytest.raises(gs.StudioError) as e:
        gs.validate_state({"schema": 9})
    assert e.value.code == "incompatible"


def test_operations_undo_and_live_commands_are_deterministic():
    s0 = gs.empty_state()
    t = gs.validate_op({"kind": "transform", "id": "Main:/Boat", "value": {"p": [1, 0, 0]}, "previous": {"p": [0, 0, 0]}})
    s1 = gs.apply_op(s0, t)
    assert s1["objects"]["Main:/Boat"]["t"]["p"] == [1.0, 0.0, 0.0] and s0 == gs.empty_state()
    assert gs.live_command(t, True) == ["transform", "Main:/Boat", {"p": [0.0, 0.0, 0.0]}]
    sp = gs.validate_op({"kind": "spawn", "id": "studio:1", "asset": "palm"})
    s2 = gs.apply_op(s1, sp)
    assert gs.live_command(sp, True) == ["destroy", "studio:1"] and gs.live_command(sp, False) == ["spawn", "palm", "studio:1"]
    d = gs.validate_op({"kind": "delete", "id": "studio:1"})
    assert gs.apply_op(s2, d)["spawned"] == []                     # a created object is simply no longer created
    d2 = gs.validate_op({"kind": "delete", "id": "Main:/Rock"})
    assert gs.apply_op(s2, d2)["deleted"] == ["Main:/Rock"] and gs.live_command(d2, True) == ["restore", "Main:/Rock"]
    with pytest.raises(gs.StudioError):
        gs.validate_op({"kind": "spawn", "id": "Main:/x", "asset": "a"})
    with pytest.raises(gs.StudioError):
        gs.validate_op({"kind": "prop", "id": "x", "key": "Light.intensity", "value": {"a": 1}})


def test_protection_globs_cover_categories_and_custom_paths():
    prot = {"categories": ["materials", "world"], "paths": ["Assets/Boats/**"]}
    bad = gs.violations(prot, ["Assets/Art/Water.shader", "Assets/Scenes/level_Island.unity", "Assets/Boats/Hull/x.cs",
                               "Assets/Scripts/Boat/Engine.cs", "Assets/Resources/nova-studio.json", "README.md"])
    assert [b["path"] for b in bad] == ["Assets/Art/Water.shader", "Assets/Scenes/level_Island.unity", "Assets/Boats/Hull/x.cs",
                                        "Assets/Resources/nova-studio.json"]
    assert {b["category"] for b in bad} == {"materials", "world", "custom", "game_studio"}
    assert gs.violations({"categories": ["gameplay"]}, ["Assets/Scripts/Boat/Engine.cs"])[0]["category"] == "gameplay"
    with pytest.raises(gs.StudioError):
        gs._protection({"paths": ["../etc/**"]})


# ── projects, edits, undo/redo ──────────────────────────────────────────────────────────────────────────────────────
async def test_link_edit_undo_redo_and_protected_categories(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    r = await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "Game", "repo": "o/game", "branch": "main"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["origin"]["adopted"] and p["origin"]["editor"] == "6000.3.10f1" and p["state"] == gs.empty_state()
    pid = p["id"]
    url = f"/autopilot/api/studio/projects/{pid}"
    assert (await client.post(url + "/ops", json={"op": {"kind": "active", "id": "x", "value": False}})).status_code in (401, 403)
    op = {"kind": "prop", "id": "Main:/Sun", "key": "Light.intensity", "value": 1.4, "previous": 1.0, "category": "visual"}
    r = (await client.post(url + "/ops", headers=WRITE, json={"op": op})).json()
    assert r["project"]["state"]["objects"]["Main:/Sun"]["props"]["Light.intensity"] == 1.4 and r["project"]["dirty"]
    await client.post(url + "/ops", headers=WRITE, json={"op": {"kind": "transform", "id": "Main:/Boat", "value": {"p": [0, 1, 0]},
                                                                 "previous": {"p": [0, 0, 0]}}})
    u = (await client.post(url + "/undo", headers=WRITE)).json()
    assert u["live"] == ["transform", "Main:/Boat", {"p": [0.0, 0.0, 0.0]}] and "Main:/Boat" not in u["project"]["state"]["objects"]
    rd = (await client.post(url + "/redo", headers=WRITE)).json()
    assert rd["live"][0] == "transform" and rd["project"]["state"]["objects"]["Main:/Boat"]["t"]["p"] == [0.0, 1.0, 0.0]
    await client.post(url + "/undo", headers=WRITE)
    await client.post(url + "/ops", headers=WRITE, json={"op": {"kind": "active", "id": "Main:/Rock", "value": False}})
    assert (await client.post(url + "/redo", headers=WRITE)).status_code == 409     # a new edit ended the redo branch
    h = (await client.get(url + "/history", headers=ADMIN)).json()
    assert [o["op"]["kind"] for o in h["ops"]] == ["active", "prop"]
    # protection: the owner locks visual direction; edits in that category are refused (423)
    r = await client.put(url + "/protection", headers=WRITE, json={"data": {"categories": ["visual", "nonsense"]}})
    assert r.json()["protection"]["categories"] == ["visual"]
    r = await client.post(url + "/ops", headers=WRITE, json={"op": {**op, "value": 3.0}})
    assert r.status_code == 423 and r.json()["error"] == "protected"


async def test_save_commits_canonical_state_detects_conflicts_and_pulls(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    pid = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "main"})).json()["id"]
    url = f"/autopilot/api/studio/projects/{pid}"
    await client.post(url + "/ops", headers=WRITE, json={"op": {"kind": "transform", "id": "Main:/Boat", "value": {"p": [2, 0, 0]}}})
    r = (await client.post(url + "/save", headers=WRITE, json={"message": "first"})).json()
    assert r["revision"] == 1 and not r["project"]["dirty"]
    saved = json.loads(gh.files("o/game", "main")[gs.STATE_PATH])
    assert saved["revision"] == 1 and saved["objects"]["Main:/Boat"]["t"]["p"] == [2.0, 0.0, 0.0]
    assert gh.files("o/game", "main")[gs.STATE_PATH] == gs.canonical(saved)
    # another device saves revision 5 on GitHub: the next save is refused with the remote revision
    other = dict(saved, revision=5, deleted=["Main:/Rock"])
    gh.put("o/game", "main", gs.STATE_PATH, gs.canonical(other))
    await client.post(url + "/ops", headers=WRITE, json={"op": {"kind": "active", "id": "Main:/Sun", "value": False}})
    r = await client.post(url + "/save", headers=WRITE, json={})
    assert r.status_code == 409 and r.json()["error"] == "conflict" and r.json()["remote_revision"] == 5
    rem = (await client.get(url + "/remote", headers=ADMIN)).json()
    assert rem["conflict"] and rem["revision"] == 5 and rem["compatible"]
    # load the GitHub version: an undoable replace that asks the preview to reload
    pl = (await client.post(url + "/pull", headers=WRITE)).json()
    assert pl["live"] == ["reload"] and pl["project"]["state"]["deleted"] == ["Main:/Rock"]
    u = (await client.post(url + "/undo", headers=WRITE)).json()
    assert u["live"] == ["reload"] and u["project"]["state"]["objects"]["Main:/Sun"]["active"] is False
    # overwrite deliberately
    r = (await client.post(url + "/save", headers=WRITE, json={"force": True})).json()
    assert r["revision"] == 6 and json.loads(gh.files("o/game", "main")[gs.STATE_PATH])["revision"] == 6
    # a newer schema on GitHub is never loaded
    gh.put("o/game", "main", gs.STATE_PATH, json.dumps({"schema": 2, "revision": 9}).encode())
    assert (await client.post(url + "/pull", headers=WRITE)).status_code == 409
    # checkpoints restore as a replace
    h = (await client.get(url + "/history", headers=ADMIN)).json()
    first = [c for c in h["checkpoints"] if c["revision"] == 1][0]
    res = (await client.post(url + f"/checkpoints/{first['id']}/restore", headers=WRITE)).json()
    assert res["live"] == ["reload"] and res["project"]["state"]["objects"] == {"Main:/Boat": {"t": {"p": [2.0, 0.0, 0.0]}}}


async def test_link_refuses_non_unity_and_reads_saved_edits(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    gh.repos["o/game"]["refs"]["plain"] = gh.seed("o/game", "plain", {"README.md": b"x"})
    r = await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "plain"})
    assert r.status_code == 422 and r.json()["error"] == "not_unity"
    st = gs.validate_state({"revision": 4, "objects": {"Main:/Boat": {"active": False}}})
    gh.put("o/game", "main", gs.STATE_PATH, gs.canonical(st))
    p = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "main"})).json()
    assert p["state"]["revision"] == 4 and p["base_revision"] == 4 and not p["dirty"]


# ── agents: protection on change sets, Service Desk requests ───────────────────────────────────────────────────────
async def test_agent_change_sets_touching_protected_paths_are_refused(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    pid = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "main"})).json()["id"]
    svc.set_protection(pid, {"categories": ["materials"], "paths": ["Assets/Art/Boats/**"]})
    now = time.time()
    tid = ctrl.db.x("INSERT INTO tickets(title,description,type,profile,project,repo,base,model,priority,acceptance,budget_usd,"
                    "status,revision,created,updated,options) VALUES('t','d','xbox','xbox','o/game','o/game','main','m','normal',"
                    "'',0,'new',1,?,?,?)", (now, now, json.dumps({"studio": {"project_id": pid}}))).lastrowid
    ctrl.db.x("INSERT INTO ticket_runs(ticket_id,task_id,revision,mode,created) VALUES(?,?,?,?,?)", (tid, 77, 1, "new", now))
    mgr.studio_guard(77, ["Assets/Scripts/Engine.cs"])                       # allowed
    with pytest.raises(AgentError) as e:
        mgr.studio_guard(77, ["Assets/Scripts/Engine.cs", "Assets/Art/Water.mat", "Assets/Resources/nova-studio.json"])
    assert e.value.code == "protected" and e.value.status == 423
    assert {v["category"] for v in e.value.data["violations"]} == {"materials", "game_studio"}
    mgr.studio_guard(78, ["Assets/Art/Water.mat"])                           # not a Game Studio request: no effect


async def test_ai_request_is_a_service_desk_ticket_with_protection_context(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    pid = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "Boats", "repo": "o/game", "branch": "main"})).json()["id"]
    svc.set_protection(pid, {"categories": ["world", "camera"]})
    r = await client.post(f"/autopilot/api/studio/projects/{pid}/requests", headers=WRITE,
                          json={"description": "Add a lap timer to the race HUD"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["type"] == "xbox" and t["repo"] == "o/game" and t["options"]["studio"] == {"project_id": pid}
    assert "World geometry" in t["description"] and "Camera" in t["description"] and gs.STATE_PATH in t["description"]
    listed = (await client.get(f"/autopilot/api/studio/projects/{pid}/requests", headers=ADMIN)).json()
    assert [x["id"] for x in listed] == [t["id"]]


# ── import of a public Unity project (Boat Attack) ─────────────────────────────────────────────────────────────────
async def test_public_import_checks_licence_creates_private_repo_and_finishes(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    body = {"mode": "import", "name": "Boat Attack", "url": "https://github.com/Unity-Technologies/BoatAttack", "ref": "main",
            "repo_name": "boat-attack-nova", "game": "BoatAttack"}
    gh.licence_text = "All rights reserved."
    r = await client.post("/autopilot/api/studio/projects", headers=WRITE, json=body)
    assert r.status_code == 422 and r.json()["error"] == "licence" and "octo/boat-attack-nova" not in gh.repos
    gh.licence_text = "Unity Companion License (“License”) Software Copyright © 2019 Unity Technologies ApS"
    r = await client.post("/autopilot/api/studio/projects", headers=WRITE, json=body)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["repo"] == "octo/boat-attack-nova" and p["branch"] == "nova-studio" and p["origin"]["status"] == "importing"
    assert "Unity Companion" in p["origin"]["licence"]["name"] and p["origin"]["upgraded_from"] == "6000.2.0b8"
    assert runner.adopt_requests[0]["upgrade_editor"] and set(runner.adopt_requests[0]["files"]) == {
        "ProjectSettings/ProjectVersion.txt", "Packages/manifest.json", ".gitignore"}
    main = gh.files("octo/boat-attack-nova", "main")
    wf = main[".github/workflows/nova-import.yml"].decode()
    assert "Unity-Technologies/BoatAttack" in wf and gh.repos["Unity-Technologies/BoatAttack"]["refs"]["main"] in wf
    assert ".nova/import/overlay/nova-xbox.json" in main and ".nova/import/overlay/.github/workflows/nova-unity.yml" not in main
    # the upstream repository was only read
    assert not [c for c in gh.calls if c[0] != "GET" and "/repos/Unity-Technologies/" in c[1]]
    # builds wait for the import; finishing before the job pushed its result changes nothing
    assert (await client.post(f"/autopilot/api/studio/projects/{p['id']}/builds", headers=WRITE, json={"target": "web"})).status_code == 409
    assert (await client.post(f"/autopilot/api/studio/projects/{p['id']}/import/finish", headers=WRITE)).json()["origin"]["status"] == "importing"
    # the import job pushes nova-import/result; NOVA adds its workflow on nova-studio and makes it the default branch
    gh.seed("octo/boat-attack-nova", "nova-import/result", {"ProjectSettings/ProjectVersion.txt": PV, "nova-xbox.json": b"{}"})
    done = (await client.post(f"/autopilot/api/studio/projects/{p['id']}/import/finish", headers=WRITE)).json()
    assert done["origin"]["status"] == "ready" and "workflow_b64" not in done["origin"]
    studio_files = gh.files("octo/boat-attack-nova", "nova-studio")
    assert studio_files[".github/workflows/nova-unity.yml"] == b"name: nova-unity\n" and "nova-xbox.json" in studio_files
    assert gh.repos["octo/boat-attack-nova"]["default"] == "nova-studio"


def test_import_workflow_is_valid_and_pins_the_commit():
    wf = gs.import_workflow("Unity-Technologies/BoatAttack", "9" * 40)
    assert "git fetch -q --depth 1 origin " + "9" * 40 in wf and "${{ github.token }}" in wf and "${GITHUB_REPOSITORY}" in wf
    assert "rm -rf .github" in wf and "filter=lfs" in wf and "contents: write" in wf


# ── Asset Library ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_curated_collection_is_licence_checked():
    col = gs.GameStudio.collection()
    assert col["items"], "the Boat Attack collection must not be empty"
    ids = set()
    for i in col["items"]:
        assert i["id"] not in ids and i["licence"] == "CC0-1.0" and i["source_id"] and i["title"] and i["page"].startswith("https://")
        assert i["category"] in gs.CATEGORIES and i["group"] and i["kind"]   # protection category + library shelf
        ids.add(i["id"])
        if not i["source_id"].startswith("polyhaven:"):
            assert i.get("members"), f"{i['id']}: a pack asset names the files to import"


async def test_adding_a_library_asset_commits_files_ledger_and_definition(studio):
    ctrl, mgr, gh, runner, client, svc = studio
    pid = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "main"})).json()["id"]
    item = gs.GameStudio.collection()["items"][0]
    r = await client.post(f"/autopilot/api/studio/projects/{pid}/library", headers=WRITE, json={"id": item["id"]})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["needs_build"] and runner.asset_requests[0]["id"] == item["source_id"]
    files = gh.files("o/game", "main")
    defs = json.loads(files[gs.DEFS_PATH])
    a = [x for x in defs["assets"] if x["library_id"] == item["id"]][0]
    assert a["resource"].startswith("NovaLibrary/") and a["licence"] == "CC0-1.0"
    assert files["assets.lock.json"] and files["CREDITS.md"] == b"credits" and any(k.endswith("Palm.fbx") for k in files)
    assert (await client.post(f"/autopilot/api/studio/projects/{pid}/library", headers=WRITE, json={"id": "nope"})).status_code == 404


async def test_browser_build_is_reused_when_only_saved_edits_changed(studio):
    """CI efficiency: saved edits alone never cost a WebGL build (the preview applies them); any other change builds."""
    ctrl, mgr, gh, runner, client, svc = studio
    pid = (await client.post("/autopilot/api/studio/projects", headers=WRITE, json={"name": "G", "repo": "o/game", "branch": "main"})).json()["id"]
    built = gh.repos["o/game"]["refs"]["main"]
    ctrl.db.x("INSERT INTO gs_builds(project_id,target,status,commit_sha,facts,xbox_build_id,created,updated) VALUES(?,?,?,?,?,?,?,?)",
              (pid, "web", "done", built, "{}", 7, 1, 1))
    ctrl.db.x("UPDATE gs_projects SET build_id=7 WHERE id=?", (pid,))
    op = {"kind": "transform", "id": "Main:/Boat", "value": {"p": [1, 2, 3]}}
    assert (await client.post(f"/autopilot/api/studio/projects/{pid}/ops", headers=WRITE, json={"op": op})).status_code == 200
    assert (await client.post(f"/autopilot/api/studio/projects/{pid}/save", headers=WRITE, json={})).status_code == 200
    calls = []

    async def run_ref(*a, **k):
        calls.append(a)
        return {"ran": False, "reason": "not in this test"}

    svc.agent.unity = type("U", (), {"run_ref": staticmethod(run_ref)})()
    bid = ctrl.db.x("INSERT INTO gs_builds(project_id,target,status,created,updated) VALUES(?,?,?,?,?)", (pid, "web", "running", 2, 2)).lastrowid
    await svc._build(pid, bid, "web")
    row = ctrl.db.one("SELECT * FROM gs_builds WHERE id=?", (bid,))
    assert not calls and row["status"] == "done" and row["xbox_build_id"] == 7 and json.loads(row["facts"])["reused"]
    assert row["commit_sha"] == gh.repos["o/game"]["refs"]["main"] != built
    # a code change: GitHub Actions builds it
    gh.put("o/game", "main", "Assets/Game/Boat.cs", b"class Boat {}")
    bid2 = ctrl.db.x("INSERT INTO gs_builds(project_id,target,status,created,updated) VALUES(?,?,?,?,?)", (pid, "web", "running", 3, 3)).lastrowid
    await svc._build(pid, bid2, "web")
    assert len(calls) == 1 and ctrl.db.one("SELECT status FROM gs_builds WHERE id=?", (bid2,))["status"] == "failed"
    # Xbox packages always build (they carry the edits)
    bid3 = ctrl.db.x("INSERT INTO gs_builds(project_id,target,status,created,updated) VALUES(?,?,?,?,?)", (pid, "xbox", "running", 4, 4)).lastrowid
    await svc._build(pid, bid3, "xbox")
    assert len(calls) == 2
