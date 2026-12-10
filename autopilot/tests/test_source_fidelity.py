import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from app import quality as qa, workflow
from tests.test_agent import WRITE, agents, wait_final
from tests.test_attachments import zipped
from tests.test_quality import rn, BROWSER_CHECK
from tests.test_operability import serve


def test_source_directive_survives_bullets_and_stays_a_gate():
    prompt = ("Port the attached original source game_core.js.\n- Show a loading indicator\n"
              "- Prefer bronze lettering\n- You may choose the font")
    checklist = qa.build_checklist(prompt)
    assert [c["level"] for c in checklist["criteria"]] == ["mandatory", "mandatory", "preference", "delegated"]
    assert "game_core.js" in checklist["criteria"][0]["text"]
    claims = {c["id"]: {"status": "done", "cites": [], "note": ""} for c in checklist["criteria"]}
    facts = {"cites": [{"id": cid, "path": "README.md", "exists": True} for cid in claims]}
    result = qa.judge(checklist, claims, facts, "COMPLETE")
    assert result["delivery"] == "unverified" and not result["correctable"]
    assert not workflow.classify("Build a 3D browser game by porting the attached original source.")["three_reference"]
    assert not qa.source_port("Do not port the original source.")
    assert not qa.source_port("Optionally port the original source.")


async def test_missing_original_stops_before_agent_process_and_retries_with_upload(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    ticket = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Port the attached original source. Use attached game_core.js."})).json()
    task = await wait_final(mgr, ticket["task_id"])
    assert task["outcome"] == "blocked" and not runner.calls
    assert "game_core.js" in task["error"]
    asset = mgr.attachments.save(b"globalThis.fixture=42", "game_core.js")
    response = await admin.post(f"/autopilot/api/tickets/{ticket['id']}/revise", headers=WRITE, json={
        "text": "Use the supplied file. Preserve the final frame.", "attachments": [asset["id"]]})
    assert response.status_code == 200, response.text
    tid = response.json()["task_id"]
    await wait_final(mgr, tid)
    assert any(p.endswith("/start") for _, p in runner.calls)
    assert "Preserve the final frame." in runner.meta["owner_brief"]
    assert ctrl.db.kv_get(f"task_port_{tid}")["scripts"] == [asset["sha256"]]


async def test_ticket_transfers_originals_without_rebinding_them(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    archive = mgr.attachments.save(zipped({"src/old.bb": b"Graphics3D 1024,768", "media/avatar.b3d": b"BB3D"}), "original.zip")
    ticket = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Port the attached original source. Keep all models.", "attachments": [archive["id"]]})).json()
    old = ticket["task_id"]
    await wait_final(mgr, old)
    ctrl.db.x("UPDATE tasks SET state='failed',started=NULL,error='lost' WHERE id=?", (old,))
    response = await admin.post(f"/autopilot/api/tickets/{ticket['id']}/retry", headers=WRITE)
    assert response.status_code == 200, response.text
    new = response.json()["task_id"]
    await wait_final(mgr, new)
    assert new != old and mgr.attachments.get(archive["id"])["task_id"] == old
    assert [r["id"] for r in mgr._attachment_rows(new)] == [archive["id"]]
    assert ("PUT", f"/tasks/{new}/attachments/{mgr.attachments.workspace_name(archive)}") in runner.calls
    assert "Translation" in ctrl.db.kv_get(f"task_port_{new}")["detail"]


def test_original_uploads_large_prompt_stays_bounded(agents):
    _, _, mgr, *_ = agents()
    row = mgr.attachments.save(b"original\n" * 8000, "source.js")
    manifest = mgr.attachments.prompt_manifest([row])
    assert len(manifest) < 1600 and mgr.attachments.content(row).endswith(b"original\n")
    mgr.attachments.check_requested_files([], "Optionally use attached extra.glb.")
    with pytest.raises(ValueError, match="missing"):
        mgr.attachments.check_requested_files([], "Load the attached `Original Actor.glb`.")


@pytest.mark.parametrize("execute", [False, True])
def test_chromium_distinguishes_fetch_from_original_code_execution(rn, tmp_path, execute):
    if not rn.browser_exe() or not (Path(rn.node_path()) / "playwright-core").exists():
        pytest.skip("requires Chromium and playwright-core")
    source = b"document.body.dataset.pose='standing';"
    audio = b"RIFF-test-media"
    (tmp_path / "actor.js").write_bytes(source)
    (tmp_path / "original.wav").write_bytes(audio)
    action = '<script src="actor.js"></script>' if execute else "<script>fetch('actor.js')</script>"
    (tmp_path / "index.html").write_text("<body>Playable scene" + action + "<script>fetch('original.wav')</script></body>")
    digest = hashlib.sha256(source).hexdigest()
    media = hashlib.sha256(audio).hexdigest()
    srv = serve(tmp_path)
    try:
        opts = {"url": f"http://127.0.0.1:{srv.server_port}/", "outdir": str(tmp_path), "prefix": "port",
                "exe": rn.browser_exe(), "wait_ms": 100, "port_scripts": [digest], "port_media": [media]}
        r = subprocess.run([str(BROWSER_CHECK), json.dumps(opts)], capture_output=True, timeout=60, check=True,
                           env=dict(os.environ, NODE_PATH=rn.node_path()))
        facts = json.loads(r.stdout)
        assert facts["ok"], facts.get("error")
        assert facts["executed_originals"] == ([digest] if execute else [])
        assert facts["loaded_originals"] == [media]
    finally:
        srv.shutdown()
        srv.server_close()

def test_reference_placement_and_support_with_installed_three(tmp_path):
    root = Path(__file__).resolve().parents[2]
    import shutil
    node = shutil.which("node")
    if not node:
        pytest.skip("requires Node")
    # Use NOVA's shipped Three.js, including real Matrix4 transforms and mesh raycasting.
    engine = tmp_path / "engine.mjs"
    engine.write_bytes((root / "autopilot/app/static/3d/vendor/three.module.min.js").read_bytes())
    helper = root / "agent/skills/nova-game-visual/tools/placement.mjs"
    script = """
import assert from 'node:assert/strict';
const T = await import(process.argv[2]);
const {comparePlacement, supportContact} = await import(process.argv[3]);
const source = new T.Group(), actual = new T.Group(), a = new T.Group(), b = new T.Group();
source.position.x = 5; actual.rotation.y = 0.8;
source.add(a); actual.add(b);
const opts = {actualFrame: actual, referenceFrame: source};
assert.ok(comparePlacement(T,b,a,opts).ok);
b.scale.x = -1;
assert.ok(!comparePlacement(T,b,a,opts).ok);
b.scale.x = 1; b.rotation.y = Math.PI;
assert.ok(!comparePlacement(T,b,a,opts).ok);
b.rotation.y = 0; b.position.x = 2;
assert.ok(!comparePlacement(T,b,a,opts).ok);
const floor = new T.Mesh(new T.BoxGeometry(4,1,4));
floor.position.y = -0.5;
const anchor = new T.Object3D();
const sample = () => supportContact(T, anchor, floor, new T.Vector3(0,-1,0), {reach: 0.5, tolerance: 0.01}).state;
assert.equal(sample(),'supported');
anchor.position.y = 0.2; assert.equal(sample(),'floating');
anchor.position.y = -0.1; assert.equal(sample(),'penetrating');
anchor.position.x = 8; assert.equal(sample(),'unknown');
"""
    fixture = tmp_path / "compare.mjs"
    fixture.write_text(script)
    subprocess.run([node, str(fixture), str(engine), str(helper)], check=True)


def test_godot_targets_select_editor_and_independent_checks():
    for target, expected in (("native desktop", "native"), ("web browser", "web")):
        w = workflow.classify("Build a Godot 4 game for " + target)
        assert "nova-godot4" in w["skills"] and not w["three_reference"]
        assert w["operability"]["godot4"] == expected
        checklist = qa.build_checklist("Build a Godot 4 game for " + target)
        spec = qa.verify_spec(checklist, {}, False, operability=w["operability"])
        assert spec["browser"] is (expected == "web")
        verdict = qa.judge(checklist, {}, {}, "COMPLETE", operability=w["operability"])
        checks = {c["id"]: c["status"] for c in verdict["checks"]}
        assert checks["godot4_scene"] == "unavailable"
        assert ("godot4_web" in checks) is (expected == "web")
    assert "nova-godot4" not in workflow.classify("Make a game without Godot using Three.js.")["skills"]


def test_reference_landmarks_skip_pose_dependent_joints():
    from app.attachments import _landmarks
    doc = {"nodes": [{"name": "room", "children": [1, 2]},
                     {"name": "door", "translation": [0, 0, 2]},
                     {"name": "hand", "translation": [1, 2, 3]}], "skins": [{"joints": [2]}]}
    assert _landmarks(doc) == [{"parent": "room", "node": "door", "translation": [0, 0, 2]}]
