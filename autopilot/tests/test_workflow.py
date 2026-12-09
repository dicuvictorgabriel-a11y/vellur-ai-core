"""Workflow & design intelligence (app/workflow.py, docs/intelligence/): classification, skill choice, prompt, the
runner's per-task skill folder, the design detector and the quality gate's advisory design check."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app import quality as qa
from app import workflow as wf
from app.tickets import TYPES
from tests.test_agent import agents, oc, wait_final  # noqa: F401  (fixture reused)

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "agent" / "runner.py"
SKILLS = ROOT / "agent" / "skills"


def req(text: str, ttype: str = "development", acceptance: str = "") -> str:
    acc = f"\n\nAcceptance criteria (the owner checks these):\n{acceptance}" if acceptance else ""
    return f"{text}{acc}\n\nRequest NOVA-0009 · {TYPES[ttype]}. Implement the change in the repository."


# ── classification (deterministic, no model call) ──────────────────────────────────────────────
def test_type_labels_match_the_ticket_types():
    assert wf.TYPE_LABELS == {label: key for key, label in TYPES.items()}
    assert wf.ticket_type(req("x", "3d")) == "3d" and wf.ticket_type("plain task") == ""


def test_mobile_gameplay_standards_are_selected_without_a_mobile_request():
    new = wf.classify(req("Build a racing game with boats and a third-person camera."))
    fix = wf.classify(req("Fix vehicle steering so forward-right turns the boat right.", "bug"))
    for selected in (new, fix):
        assert "nova-operability" in selected["skills"]
        assert "stationary swipe look" in wf.prompt_section(selected)
        assert any("input_integrity" in c["needs"] and "tests" in c["needs"]
                   for c in wf.operability_criteria(selected))
    assert not wf.classify(req("Fix autosave in a 3D camera editor."))["gameplay_controls"]
    assert not wf.classify(req("Deploy a gameplay test runner.", "infrastructure"))["gameplay_controls"]

    checklist = {"criteria": []}
    qa.add_standard_criteria(checklist, wf.operability_criteria(fix))
    result = qa.judge(checklist, {"C1": {"status": "done"}}, {
        "cites": [{"id": "C1", "path": "vehicle.test.js", "exists": True}],
        "tests": {"ran": False, "reason": "no project test result"},
    }, "COMPLETE")
    assert result["delivery"] == "unverified" and not result["correctable"]


def test_browser_game_defaults_preserve_explicit_engine_choices():
    three = wf.classify(req("Build a 3D browser game with character movement and swipe camera."))
    assert three["three_reference"] and "nova-game-visual" in three["skills"]
    assert "start with Three.js" in wf.prompt_section(three)
    assert not wf.classify(req("Build a 3D browser game with Godot and keyboard movement."))["three_reference"]
    assert not wf.classify(req("Build a 3D editor for switching camera angles."))["three_reference"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is required for the browser adapter test")
def test_mobile_control_adapter_keeps_held_inputs_independent():
    module = SKILLS / "nova-operability" / "references" / "mobile-controls.mjs"
    subprocess.run(["node", "--input-type=module", "-", module.as_uri()], check=True, text=True, input="""
        import assert from 'node:assert/strict';
        const {mobileControls} = await import(process.argv[2]);
        globalThis.window = new EventTarget();
        globalThis.document = new EventTarget();
        function control() {
          return Object.assign(new EventTarget(), {
            style: {}, setPointerCapture() {}, hasPointerCapture() { return false; }
          });
        }
        function send(el, type, id, x = 0, y = 0) {
          el.dispatchEvent(Object.assign(new Event('pointer' + type), {
            pointerId: id, clientX: x, clientY: y, pointerType: 'touch'
          }));
        }
        const stick = control(), look = control(), throttle = control(), brake = control(), action = control();
        const input = mobileControls({stick, look, throttle, brake, action});
        assert(throttle.hidden && brake.hidden);
        send(look, 'down', 1); send(look, 'move', 1, 23, -10);
        assert.deepEqual(input.takeLook(), {yaw:23, pitch:10});
        send(stick, 'down', 2); send(stick, 'move', 2, -25, -28);
        send(action, 'down', 3);
        assert(input.read().right < 0 && input.read().forward > 0 && input.read().action);
        input.setMode('vehicle');
        assert(!throttle.hidden && !brake.hidden && !input.read().action && input.read().forward === 0);
        send(stick, 'down', 4); send(stick, 'move', 4, 36, -45);
        assert(input.read().steer > 0 && !input.read().accelerate && input.read().forward === 0);
        send(throttle, 'down', 5); send(look, 'down', 6); send(look, 'move', 6, 12, 0);
        assert(input.read().accelerate && input.read().steer > 0 && input.takeLook().yaw === 12);
        send(look, 'cancel', 6);
        assert(input.read().accelerate && input.read().steer > 0);
        send(look, 'down', 7); send(look, 'move', 7, -12, 0);
        assert.equal(input.takeLook().yaw, -12);
        send(throttle, 'up', 5); send(brake, 'down', 8);
        assert(!input.read().accelerate && input.read().brake && input.read().steer > 0);
        input.setMode('foot');
        assert(throttle.hidden && brake.hidden && !input.read().brake && input.read().steer === 0);
        input.dispose();
    """, timeout=10)


def test_small_ui_change_gets_only_the_light_design_skills():
    w = wf.classify(req("Make the button on the settings page green instead of blue."))
    assert w["class"] == "simple" and w["visual"] and w["scope"] == "small"
    assert w["skills"] == ["nova-design", "nova-operability", "playwright-cli", "verification-before-completion"]
    assert "frontend-design" not in w["skills"] and "ui-ux-pro-max" not in w["skills"]
    assert w["stages"] == ["understand", "implement", "verify", "deliver"]


def test_3d_application_gets_the_full_design_workflow_without_tdd():
    w = wf.classify(req("Build an audio-reactive Three.js city with particles and a control panel.", "creative"))
    assert w["class"] == "visual_3d" and w["reason"] == "ticket type creative" and w["scope"] == "full"
    assert {"nova-design", "frontend-design", "ui-ux-pro-max", "playwright-cli"} <= set(w["skills"])
    assert "test-driven-development" not in w["skills"]
    assert {"design", "refine", "verify"} <= set(w["stages"])


def test_backend_bug_gets_debugging_skills_and_no_design():
    w = wf.classify(req("The /api/export endpoint crashes with a traceback when the invoice list is empty."))
    assert w["class"] == "bugfix" and not w["visual"]
    assert w["skills"] == ["systematic-debugging", "test-driven-development", "verification-before-completion"]
    assert "design" not in w["stages"]


def test_analysis_and_research_never_get_design_skills():
    a = wf.classify(req("Analyse the login page of example.com and its bundle.", "analysis"))
    r = wf.classify(req("Compare charting libraries for our dashboard UI.", "research"))
    assert (a["class"], r["class"]) == ("analysis", "research")
    assert not a["visual"] and not r["visual"] and r["skills"] == []


def test_new_website_and_large_feature_add_planning():
    w = wf.classify(req("Create a website for a bakery with a menu, opening hours and a contact form."))
    assert w["class"] == "new_app" and w["scope"] == "full" and "writing-plans" in w["skills"]
    big = wf.classify(req("Add invoice export to the backend service. " * 40))
    assert big["class"] == "feature" and big["large"] and "writing-plans" in big["skills"] and "plan" in big["stages"]
    many = wf.classify(req("Add invoice export."), criteria=7)
    assert many["large"]


def test_specific_ticket_type_wins_and_generic_types_follow_the_text():
    assert wf.classify(req("Make the button blue", "bug"))["class"] == "bugfix"
    assert wf.classify(req("Redesign the settings page with a new look", "design"))["class"] == "redesign"
    assert wf.classify(req("Add CSV export to the API"))["class"] == "feature"
    assert wf.classify("Add CSV export to the API")["class"] == "feature"      # plain task without a ticket


def test_design_intelligence_off_removes_the_visual_modifier():
    w = wf.classify(req("Make the button on the settings page green."), design=False)
    assert not w["visual"] and "nova-design" not in w["skills"]


def test_every_chosen_skill_is_registered_and_vendored():
    ids = set(wf.skill_ids())
    data = wf.load()
    used = {s for c in data["classes"] for s in c["skills"]}
    used |= {s for m in ("small", "full") for s in data["modifiers"]["visual"][m]["skills"]}
    used |= set(data["modifiers"]["large"]["skills"])
    assert used <= ids
    for sid in ids - {"playwright-cli"}:                    # playwright-cli is installed by @playwright/cli
        text = (SKILLS / sid / "SKILL.md").read_text()
        assert text.startswith("---\nname: " + sid + "\n"), sid
        assert any((SKILLS / sid / n).exists() for n in ("LICENSE", "LICENSE.txt")) or sid.startswith("nova-")


def test_docs_copies_of_the_data_files_are_identical():
    for name in ("workflow.json", "skills-registry.json"):
        a = (ROOT / "autopilot" / "app" / "intelligence" / name).read_bytes()
        assert a == (ROOT / "docs" / "intelligence" / name).read_bytes(), name
        json.loads(a)


def test_prompt_section_is_short_and_names_skills_and_run_rules():
    w = wf.classify(req("Create a website for a bakery with a menu and contact form."))
    text = wf.prompt_section(w)
    assert len(text) < 1900       # +~270 chars for operability and reuse-first (docs/intelligence/BENCHMARKS.md)
    assert "`nova-design`" in text and "`ui-ux-pro-max`" in text and "PRODUCT.md and DESIGN.md" in text
    assert "STATUS: BLOCKED" in text and ".nova/plan.md" in text and "no subagents" in text
    small = wf.prompt_section(wf.classify(req("Fix the crash in the export endpoint")))
    assert "DESIGN.md first" not in small and len(small) < 1200


# ── AgentManager wiring ────────────────────────────────────────────────────────────────────────
async def test_runner_receives_the_chosen_skills_and_the_workflow_section(agents):
    ctrl, router, mgr, runner, gh, admin = agents(workflow=True)
    runner.runs = [[oc("step_start"), oc("text", text="Done.\nSTATUS: COMPLETE"), oc("step_finish", reason="stop")]]
    tid = (await mgr.create(req("Make the button on the settings page green instead of blue."), "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert runner.meta["skills"] == ["nova-design", "nova-operability", "playwright-cli", "verification-before-completion"]
    assert "## NOVA workflow for this task (Simple change, visual interface)" in runner.meta["prompt"]
    assert mgr.detail(tid)["workflow"]["class"] == "simple"


async def test_gameplay_request_sends_the_mobile_standard_to_the_runner(agents):
    _, _, mgr, runner, _, _ = agents(workflow=True)
    runner.runs = [[oc("text", text="Done.\nSTATUS: COMPLETE"), oc("step_finish", reason="stop")]]
    tid = (await mgr.create(req("Fix vehicle steering so forward-right really turns right.", "bug"), "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert "nova-operability" in runner.meta["skills"]
    assert "Mobile gameplay is a default" in runner.meta["prompt"]


async def test_workflow_off_keeps_the_previous_payload(agents):
    ctrl, router, mgr, runner, gh, admin = agents(workflow=False)
    runner.runs = [[oc("step_start"), oc("text", text="Done.\nSTATUS: COMPLETE"), oc("step_finish", reason="stop")]]
    tid = (await mgr.create(req("Make the button green."), "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert "skills" not in runner.meta and "NOVA workflow for this task" not in runner.meta["prompt"]
    assert mgr.detail(tid)["workflow"] == {}


async def test_visual_task_asks_the_gate_for_the_design_detector(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    cited = "## Acceptance\n- C1: done — `index.html` `green`\nSTATUS: COMPLETE"
    runner.runs = [[oc("step_start"), oc("text", text=cited), oc("step_finish", reason="stop")]]
    runner.verify_facts = lambda spec: {"design": {"ran": True, "files": 1, "total": 1, "counts": {"gradient-text": 1},
                                                   "findings": [{"rule": "gradient-text", "name": "Gradient text",
                                                                 "file": "index.html", "line": 3}]}}
    tid = (await mgr.create(req("Make the button on the settings page green instead of blue."), "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert runner.verify_specs[0]["design"] is True
    checks = {c["id"]: c for c in mgr.quality_view(tid)["checks"]}
    assert checks["design"]["status"] == "warning" and not checks["design"]["mandatory"]
    assert "gradient-text ×1" in checks["design"]["detail"]


# ── quality gate: the design check is advisory ─────────────────────────────────────────────────
def test_design_check_never_fails_the_delivery():
    c = qa.build_checklist("Change the backend config.")
    claims = qa.parse_acceptance("## Acceptance\n- C1: done — `a.py` `x`")
    facts = {"cites": [{"id": "C1", "path": "a.py", "quote": "x", "exists": True, "found": True}],
             "design": {"ran": True, "files": 2, "total": 3, "counts": {"side-tab": 2, "dark-glow": 1},
                        "findings": [{"rule": "side-tab", "name": "Side tab", "file": "a.css", "line": 4}]}}
    v = qa.judge(c, claims, facts, "COMPLETE", design=True)
    d = next(x for x in v["checks"] if x["id"] == "design")
    assert d["status"] == "warning" and "side-tab ×2" in d["detail"] and v["delivery"] == "verified"
    skipped = qa.judge(c, claims, {**facts, "design": {"ran": False, "reason": "no interface file was changed"}},
                       "COMPLETE", design=True)
    assert next(x for x in skipped["checks"] if x["id"] == "design")["status"] == "skipped"
    assert all(x["id"] != "design" for x in qa.judge(c, claims, facts, "COMPLETE")["checks"])


# ── runner: per-task skills folder and the real detector ───────────────────────────────────────
@pytest.fixture
def rn(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORK", str(tmp_path / "work"))
    monkeypatch.setenv("NOVA_SKILLS", str(SKILLS))
    spec = importlib.util.spec_from_file_location("runner_workflow", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_runner_exposes_only_the_chosen_installed_skills(rn, tmp_path):
    t = {"dir": str(tmp_path / "t7")}
    os.makedirs(t["dir"])
    folder = rn.task_skills_dir({"skills": ["nova-design", "systematic-debugging", "../etc", "not-installed"]}, t)
    assert sorted(os.listdir(folder)) == ["nova-design", "systematic-debugging"]
    assert os.path.realpath(os.path.join(folder, "nova-design")) == str(SKILLS / "nova-design")
    cfg = rn.opencode_config({"model": "vellur-coder", "proxy_url": "http://p", "proxy_token": "t",
                              "skills": ["nova-design"]}, t)
    assert cfg["skills"] == {"paths": [folder]} and os.listdir(folder) == ["nova-design"]
    assert rn.task_skills_dir({"skills": []}, t) == ""
    assert "skills" not in rn.opencode_config({"model": "vellur-coder", "proxy_url": "http://p", "proxy_token": "t",
                                               "skills": []}, t)


def test_runner_without_skill_choice_keeps_the_previous_behaviour(rn, tmp_path):
    # An older controller sends no "skills" key: every installed skill stays available (playwright-cli decides).
    expected = rn.SKILLS_DIR if os.path.isfile(os.path.join(rn.SKILLS_DIR, "playwright-cli", "SKILL.md")) else ""
    assert rn.task_skills_dir({}, {"dir": str(tmp_path)}) == expected


IMPECCABLE = os.environ.get("NOVA_IMPECCABLE") or shutil.which("impeccable")


@pytest.mark.skipif(not IMPECCABLE, reason="impeccable is installed only in the agent image")
def test_design_detector_reports_findings_on_changed_files_only(rn, tmp_path, monkeypatch):
    monkeypatch.setattr(rn, "IMPECCABLE", IMPECCABLE)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "index.html").write_text(
        "<!doctype html><html><head><style>h1{background:linear-gradient(90deg,#7c3aed,#3b82f6);"
        "-webkit-background-clip:text;background-clip:text;color:transparent}</style></head>"
        "<body><h1>Supercharge your workflow</h1></body></html>")
    (repo / "old.html").write_text("<p style='background:linear-gradient(#a855f7,#6366f1);"
                                   "-webkit-background-clip:text;color:transparent'>old</p>")
    out = rn.design_facts(str(repo), dict(os.environ), ["index.html", "server.py"])
    assert out["ran"] and out["files"] == 1 and out["total"] >= 1
    assert {f["file"] for f in out["findings"]} == {"index.html"}
    assert "gradient-text" in out["counts"]
    assert rn.design_facts(str(repo), dict(os.environ), ["server.py"]) == {"ran": False,
                                                                         "reason": "no interface file was changed"}


def test_design_detector_missing_is_reported_not_crashed(rn, tmp_path, monkeypatch):
    monkeypatch.setattr(rn, "IMPECCABLE", str(tmp_path / "nope"))
    monkeypatch.setattr(rn.shutil, "which", lambda name: None)
    out = rn.design_facts(str(tmp_path), {}, ["index.html"])
    assert out == {"ran": False, "reason": "the design detector (impeccable) is not installed in the agent image"}


def test_unity_game_requests_get_the_playtest_and_topic_skills_and_godot_ones_do_not():
    from app.agent import playtest_vision_note
    brawler = wf.classify(req("Unity 6 physics brawler: active ragdoll fighters, melee combat with hit-stop, breakable "
                              "props and premium lighting.", "xbox"))
    assert brawler["class"] == "xbox_game"
    for s in ("nova-unity-game", "nova-unity-playtest", "nova-unity-ragdoll", "nova-unity-combat", "nova-unity-sandbox",
              "nova-unity-look"):
        assert s in brawler["skills"], s
    assert "nova-game-feel" not in brawler["skills"]          # Godot-only library
    godot = wf.classify(req("A first-person shooter with enemies, combat and footstep audio.", "xbox"))
    assert "nova-game-feel" in godot["skills"]
    assert not [s for s in godot["skills"] if s.startswith("nova-unity")]   # topic skills need Unity in the request
    menu = wf.classify(req("A Unity 6 main menu with a settings screen.", "xbox"))
    assert "nova-unity-playtest" in menu["skills"] and "nova-unity-ragdoll" not in menu["skills"]
    assert "read tool" in playtest_vision_note(True) and "advisory" in playtest_vision_note(True)
    assert "does not accept images" in playtest_vision_note(False)


def test_new_unity_games_must_not_be_a_greybox(tmp_path):
    """Owner decision 2026-12-07: no more sketches. A new Unity game (or a request about its look) gets NOVA's
    presentation standard; NOVA counts models, characters and primitives from the files and fails a greybox."""
    import importlib.util
    new = wf.classify(req("Create a new Unity 6 game for Xbox called PUNCH PARK with ragdoll dummies.", "xbox"))
    assert new["presentation"]
    crit = wf.operability_criteria(new)
    assert any(c.get("source") == "presentation" for c in crit)
    assert not wf.classify(req("A Unity 6 prototype: greybox arena to test movement.", "xbox"))["presentation"]
    assert not wf.classify(req("Fix the jump bug in my Unity game.", "xbox"))["presentation"]
    assert not wf.classify(req("Create a new Godot shooter.", "xbox"))["presentation"]

    spec = importlib.util.spec_from_file_location("runner_look", RUNNER)
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    game = tmp_path / "Assets" / "Game"
    game.mkdir(parents=True)
    (game / "Arena.cs").write_text("var p = GameObject.CreatePrimitive(PrimitiveType.Capsule);\n"
                                   "var c = GameObject.CreatePrimitive (PrimitiveType.Cube);")
    (tmp_path / "Assets" / "Nova").mkdir()
    (tmp_path / "Assets" / "Nova" / "Kit.fbx").write_text("x")           # NOVA's kit never counts
    grey = r.look_facts(str(tmp_path))
    assert grey["models"] == 0 and grey["primitives"] == 2
    bad = qa._presentation_checks(grey, True)[0]
    assert bad["status"] == "failed" and bad["mandatory"] and "nova-assets" in bad["detail"]
    assert qa._presentation_checks(grey, False)[0]["status"] == "warning"
    models = tmp_path / "Assets" / "Resources" / "Models"
    models.mkdir(parents=True)
    for n in ("Characters/HumanPlayer.fbx", "Barrel.glb", "Crate.glb", "Rock.fbx"):
        (models / n).parent.mkdir(parents=True, exist_ok=True)
        (models / n).write_text("x")
    (tmp_path / "assets.lock.json").write_text("{}")
    real = r.look_facts(str(tmp_path))
    assert real["models"] == 4 and real["character_models"] == 1 and real["ledger"]
    assert qa._presentation_checks(real, True)[0]["status"] == "passed"


def test_a_web_game_with_xbox_controller_support_is_not_a_console_game():
    """Owner report 2026-12-08 (FREEDOM): a Three.js game that asked for Xbox controller support got the native Xbox
    gate (nova-xbox.json build) and no browser check."""
    web = wf.classify("Build an open-world game in the browser. Physical Xbox controller support, touch on phones.")
    assert web["class"] != "xbox_game"
    assert wf.classify("A Three.js sandbox for Xbox and phones")["class"] != "xbox_game"
    assert wf.classify("A racing game for my Xbox Series X with the Xbox controller")["class"] == "xbox_game"


def test_infrastructure_work_is_not_treated_as_a_viewport_app():
    """NOVA-0063: a self-improvement request that merely mentions 3D/canvas was verified on NOVA's own preview (the
    dashboard), so the keyword forced workspace/orientation/touch checks the dashboard cannot satisfy (503 and
    "no workspace"). Infrastructure deliverable = plumbing; real 3D work classifies visual_3d/new_app/redesign."""
    low = "improve the mobile browser input checker for 3d canvas camera joystick viewport"
    op = wf.operability("infrastructure", low, True, True)
    assert op["viewport"] is False and op["workspace"] is False
    assert op["orientation"] is False and op["touch"] is False
    assert op["infrastructure"] is True                                  # judge skips the WebGL-canvas demand
    real = wf.operability("visual_3d", low, True, True)
    assert not real.get("infrastructure")
    assert real["viewport"] and real["workspace"] and real["orientation"] and real["touch"]
    assert wf.operability("infrastructure", low, False, True) is None   # not visual: no device checks at all


def test_game_visual_discovery_stays_selective():
    assert "nova-game-visual" in wf.skill_ids()
    assert 'nova-game-visual' in wf.classify(req('Build an Xbox exploration game.', 'xbox'))['skills']
    for prompt in ('Build a browser racing game with boats.', 'Fix camera damping in a third-person game.'):
        assert 'nova-game-visual' in wf.classify(req(prompt))['skills']
    for prompt in ('Fix Stripe checkout.', 'Deploy a gameplay test runner.'):
        assert 'nova-game-visual' not in wf.classify(req(prompt))['skills']
    result = subprocess.run([str(ROOT / 'agent/nova-capabilities'), 'search', 'lighting'],
                            capture_output=True, text=True, check=True)
    assert any(r['id'] == 'nova-game-visual' for r in json.loads(result.stdout)['results'])
    assert 'instructions' not in result.stdout
    result = subprocess.run([str(ROOT / 'agent/nova-capabilities'), 'show', 'gltf-transform'],
                            capture_output=True, text=True, check=True)
    assert 'npm ci --ignore-scripts' in result.stdout
    assert subprocess.run([str(ROOT / 'agent/nova-capabilities'), 'show', '../../etc/passwd'],
                          capture_output=True).returncode == 1


def test_capability_discovery_reads_folded_skill_metadata(tmp_path):
    skill = tmp_path / "skills" / "camera-test"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: camera-test\ndescription: >\n  Tune camera damping\n  and framing.\n---\nPrivate reference body\n")
    tools = tmp_path / "tools" / "game"
    tools.mkdir(parents=True)
    (tools / "catalog.json").write_text("[]")
    result = subprocess.run([str(ROOT / "agent/nova-capabilities"), "search", "framing"],
                            env={**os.environ, "NOVA_SHARE": str(tmp_path)}, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["count"] == 1
    assert "Private reference body" not in result.stdout


def test_dynamic_gameplay_requires_lighting_transition_evidence():
    for text in ['Build a browser game with weather and day-night progression.', 'Fix storm visibility in the racing game.']:
        assert wf.classify(req(text))['operability']['visual_states']
    assert not wf.classify(req('Build a browser chess game.'))['operability'].get('visual_states')
    assert not (wf.classify(req('Deploy the weather API.', 'infrastructure'))['operability'] or {}).get('visual_states')
