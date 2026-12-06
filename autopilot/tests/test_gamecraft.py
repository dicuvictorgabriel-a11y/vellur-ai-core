"""Game Development Intelligence (docs/GAMECRAFT.md): gameplay catalog, lessons as persistent Knowledge, the
nova-gamecraft skill and its Godot 3.6 library, and REA composed with Xbox requests."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app import gamecraft
from app import workflow as wf
from app.knowledge import Knowledge
from test_agent import ADMIN, WRITE, agents, wait_final  # noqa: F401  (agents is a fixture)
from test_xbox_engines import godot_home

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "agent" / "skills" / "nova-gamecraft"
SHOOTER = "Build a first-person shooter for the Xbox: aim down sights on LT, robot enemies that chase you around cover, pickups and a pause menu."


def test_catalog_and_docs_copy():
    a = (ROOT / "autopilot" / "app" / "intelligence" / "gamecraft.json").read_bytes()
    assert a == (ROOT / "docs" / "intelligence" / "gamecraft.json").read_bytes()
    data = json.loads(a)
    ids = [p["id"] for p in data["patterns"]]
    assert len(ids) == len(set(ids)) >= 10
    for p in data["patterns"]:
        assert p["keywords"] and p["how"] and p["verify"] and p["proven_in"], p["id"]
        if p.get("lib", "").startswith("lib/"):
            assert (SKILL / p["lib"]).is_file(), p["lib"]
    lids = [x["id"] for x in data["lessons"]]
    assert len(lids) == len(set(lids)) >= 10 and all(x["evidence"] and x["tags"] for x in data["lessons"])
    assert {"navmesh-bake-editor-only", "ogg-loop-leak", "metallic-black", "gdscript3-inference"} <= set(lids)


def test_patterns_follow_the_request():
    got = [p["id"] for p in gamecraft.patterns_for(SHOOTER)]
    assert {"ads-aim-assist", "grid-navigation", "pickups-spawns", "controller-menus"} <= set(got)
    assert got[0] in ("ads-aim-assist", "fps-controller")
    racing = [p["id"] for p in gamecraft.patterns_for("A calm puzzle game with a title screen")]
    assert "ads-aim-assist" not in racing and "controller-menus" in racing and "playtest-probes" in racing


def test_lessons_are_seeded_once_into_knowledge_and_owner_edits_survive(rig):
    ctrl = rig()
    k = Knowledge(ctrl.db)
    n = gamecraft.seed(k)
    rows = ctrl.db.all("SELECT * FROM knowledge WHERE source LIKE 'release:gamecraft-lesson:%'")
    assert len(rows) == n and all(r["namespace"] == "Known Issues" and "gamecraft" in r["tags"] for r in rows)
    assert all(r["status"] == "implemented" for r in rows)      # never "decided": that would reach every task
    nav = next(r for r in rows if r["source"].endswith("navmesh-bake-editor-only"))
    k.update(nav["id"], {"body": "Owner note: use grid_nav.gd for runtime maps."}, version=nav["version"])
    gamecraft.seed(k)
    assert ctrl.db.one("SELECT body FROM knowledge WHERE id=?", (nav["id"],))["body"].startswith("Owner note")
    assert len(ctrl.db.all("SELECT id FROM knowledge WHERE source LIKE 'release:gamecraft-lesson:%'")) == n
    # Critical lessons always; others by full-text match; the owner's own gamecraft records too.
    k.create({"namespace": "Known Issues", "title": "Splitscreen halves the frame rate", "tags": "gamecraft,performance",
              "body": "On the console, splitscreen with shadows dropped to 30 fps; turn shadows off in splitscreen."})
    titles = [r["title"] for r in gamecraft.lessons_for(k, "local splitscreen racing with shadows", limit=12)]
    assert "Splitscreen halves the frame rate" in titles
    assert any("Ogg" in t for t in titles) and any("metallic" in t.lower() for t in titles)
    titles = [r["title"] for r in gamecraft.lessons_for(k, "enemies need pathfinding navigation", limit=12)]
    assert any("navmesh" in t for t in titles)


def test_prompt_section_is_bounded_and_points_to_the_tools(rig):
    ctrl = rig()
    k = Knowledge(ctrl.db)
    gamecraft.seed(k)
    text = gamecraft.prompt_section(SHOOTER, k)
    assert len(text) <= gamecraft.PROMPT_BUDGET + 200
    assert "nova-assets search" in text and "nova-xbox playtest" in text and "nova-gamecraft" in text
    assert "wall" in text and "Lessons NOVA learned" in text


def test_skill_is_registered_for_xbox_games_with_its_library():
    w = wf.classify("A game with robots", 2, True, ttype="xbox")
    assert w["class"] == "xbox_game" and "nova-gamecraft" in w["skills"] and "nova-xbox-game" in w["skills"]
    assert "nova-gamecraft" in wf.skill_ids()
    text = (SKILL / "SKILL.md").read_text()
    assert text.startswith("---\nname: nova-gamecraft\n") and "nova-assets import" in text and "nova_state()" in text
    for f in ("lib/assets.gd", "lib/grid_nav.gd", "lib/fx.gd", "templates/playtest-shooter.json"):
        assert (SKILL / f).is_file(), f
    lib = "".join((SKILL / "lib" / f).read_text() for f in ("assets.gd", "grid_nav.gd", "fx.gd"))
    assert "res://assets/nexus" not in lib            # project-independent: no NEXUS paths
    assert "await " not in lib and "Node3D" not in lib and "@export" not in lib   # Godot 3 only
    scen = json.loads((SKILL / "templates" / "playtest-shooter.json").read_text())
    adapter = (ROOT / "agent" / "xbox" / "engines" / "godot3" / "playtest" / "nova_playtest.gd").read_text()
    for st in scen["steps"]:
        if "button" in st:
            assert f'"{st["button"]}":' in adapter
        if "expect" in st:
            assert f'"{st.get("op", "true")}":' in adapter


needs_godot = pytest.mark.skipif(not (godot_home() / "godot").exists() and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
                                 reason="Godot 3.6 not installed (CI sets NOVA_GODOT_REQUIRED=1)")

LIB_TEST = """extends SceneTree
const Fx = preload("res://lib/fx.gd")
const Assets = preload("res://lib/assets.gd")
const GridNav = preload("res://lib/grid_nav.gd")

func _init():
	var ok := 0
	var t = Fx.tex("glow")
	if t != null and t.get_width() == 64:
		ok += 1
	if Fx.tex("glow") == t:
		ok += 1
	var nav = GridNav.new()
	var cells = nav.build(Vector2(10, 10), [{"pos": Vector3(0, 1.5, 0), "size": Vector3(4, 3, 4)}])
	var path = nav.path(Vector3(0, 0, -6), Vector3(0, 0, 6))
	if cells > 100 and path.size() > 2 and not nav.is_open(Vector3(0, 0, 0)):
		ok += 1
	var ap = AnimationPlayer.new()
	var a = Animation.new()
	ap.add_animation("CharacterArmature|Run", a)
	if Assets.clip(ap, "Run") == "CharacterArmature|Run":
		ok += 1
	var s = AudioStreamOGGVorbis.new()
	s.loop = true
	var one = Fx.one_shot(s)
	if one is AudioStreamOGGVorbis and not one.loop:
		ok += 1
	print("LIB %d/5" % ok)
	ap.free()
	quit(0 if ok == 5 else 1)
"""


@needs_godot
def test_the_skill_library_runs_in_godot_3_6(tmp_path):
    proj = tmp_path / "p"
    shutil.copytree(SKILL / "lib", proj / "lib")
    (proj / "project.godot").write_text("config_version=4\n\n[application]\n\nconfig/name=\"libtest\"\n")
    (proj / "run.gd").write_text(LIB_TEST)
    p = subprocess.run([str(godot_home() / "godot"), "--no-window", "--path", str(proj), "--script", "res://run.gd"],
                       capture_output=True, text=True, timeout=180, env={**os.environ, "HOME": str(tmp_path)})
    assert "LIB 5/5" in p.stdout, p.stdout[-2000:] + p.stderr[-2000:]
    assert "SCRIPT ERROR" not in p.stdout + p.stderr


# ── prompt and REA composition ─────────────────────────────────────────────────────────────────────────────────────
async def test_xbox_requests_get_catalog_and_lessons_and_others_do_not(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = (await mgr.create("Build a native Xbox game: " + SHOOTER, "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    p = runner.meta["prompt"]
    assert "NOVA gamecraft" in p and "Gameplay catalog entries" in p and "Godot 3 imports .ogg with loop" in p
    assert "nova-gamecraft" in json.dumps(runner.meta)
    r = await admin.get("/autopilot/api/xbox/gamecraft", headers=ADMIN)
    assert r.status_code == 200 and len(r.json()["knowledge"]) == len(gamecraft.lesson_ids())
    other = (await mgr.create("Add a health endpoint and tests", "vellur-coder"))["id"]
    await wait_final(mgr, other)
    assert "NOVA gamecraft" not in runner.meta["prompt"] and "Godot 3 imports .ogg" not in runner.meta["prompt"]


async def test_xbox_requests_can_study_an_authorized_game_with_rea(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Make a native Xbox version of my old browser game.", "type": "xbox", "repo": "o/r",
        "analysis_target": "web/ (my own game's source)"})
    assert r.status_code == 400 and r.json()["error"] == "not_authorized"
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Make a native Xbox version of my old browser game.", "type": "xbox", "repo": "o/r",
        "analysis_target": "web/ (my own game's source)", "analysis_authorized": True})
    t = r.json()
    assert r.status_code == 200 and t["profile"] == "xbox" and t["options"]["tools"] == ["rea"]
    await wait_final(mgr, t["task_id"])
    assert runner.meta["tools"] == ["rea"] and "web/ (my own game's source)" in runner.meta["prompt"]
    # Without a target an Xbox request has no REA, as before.
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "A small native Xbox racing game.", "type": "xbox", "repo": "o/r"})
    t = r.json()
    await wait_final(mgr, t["task_id"])
    assert "tools" not in t["options"] and not runner.meta.get("tools")


# ── transfer evaluation ────────────────────────────────────────────────────────────────────────────────────────────
class FakeAgent:
    def __init__(self, checks, events, delivery="verified"):
        self._checks, self._events, self._delivery = checks, events, delivery

    def task(self, tid):
        return {"id": tid, "model": "vellur-coder", "state": "done", "outcome": "completed", "repo": "o/game"} if tid == 7 else None

    def quality_view(self, tid):
        return {"delivery": self._delivery, "checks": self._checks, "cost_usd": 0.42, "attempts": 1}

    def events(self, tid, after, limit):
        return self._events

    def diagnostics(self, tid):
        return {"requests": 31, "input_tokens": 900000, "output_tokens": 41000, "models": ["openrouter:cheap"]}


def _tool(tool, **inp):
    return {"kind": "tool", "data": {"tool": tool, "input": inp, "status": "completed"}}


def test_evaluation_scores_only_what_nova_verified():
    passed = lambda cid, **k: {"id": cid, "status": "passed", "detail": "", **k}   # noqa: E731
    checks = [passed("xbox_tests"), passed("xbox_playtest"), passed("xbox_build"), passed("xbox_audit"),
              passed("xbox_package"), passed("xbox_visual", mandatory=False), passed("xbox_assets")]
    events = [_tool("skill", name="nova-gamecraft"), _tool("bash", command="nova-assets search robot enemy"),
              _tool("bash", command="nova-assets import quaternius-space-kit Mech.glb --to game/assets/enemies"),
              _tool("bash", command="nova-xbox --json playtest ."), _tool("bash", command="nova-xbox test ."),
              _tool("write", filePath="game/main.gd"), {"kind": "text", "data": {"text": "done"}}]
    ev = gamecraft.evaluate(FakeAgent(checks, events), 7)
    assert ev["score"] == ev["max_score"] == 100
    assert ev["tool_use"]["nova-assets"] == {"search": 1, "import": 1} and ev["tool_use"]["nova-xbox"] == {"playtest": 1, "test": 1}
    assert ev["tool_use"]["skills_loaded"] == ["nova-gamecraft"] and ev["tool_use"]["tool_calls"] == 6
    assert ev["usage"]["output_tokens"] == 41000 and ev["usage"]["cost_usd"] == 0.42
    assert "only the owner" in ev["hardware"]
    grey = [dict(c, status="warning") if c["id"] == "xbox_visual" else dict(c, status="failed") if c["id"] == "xbox_playtest" else c
            for c in checks]
    ev = gamecraft.evaluate(FakeAgent(grey, [], delivery="failed"), 7)
    assert ev["score"] == 100 - 30 - 15 - 5 - 5 - 5 and not ev["earned"]["visual"]
    assert gamecraft.evaluate(FakeAgent([], []), 8) == {"error": "not_found"}


def test_game_lessons_stay_out_of_generic_task_and_chat_knowledge(rig):
    """Game lessons reach game requests through gamecraft.lessons_for only (2026-12-06: the word "Second" in a chat
    pulled a CHAOS lesson into the chat's knowledge block)."""
    from app.knowledge import GAME_LESSONS
    k = Knowledge(rig().db)
    gamecraft.seed(k)
    assert GAME_LESSONS == gamecraft.SOURCE
    block, ids = k.for_task("Second ragdoll joint warning per second", "")
    assert block == "" and ids == []
    assert any("parameter 2" in r["title"] for r in gamecraft.lessons_for(k, "ragdoll joint warning deprecated", limit=12))
