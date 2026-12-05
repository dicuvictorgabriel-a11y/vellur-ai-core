"""Rendered playtest and the Game Quality Engine (docs/GAMECRAFT.md).

`nova-xbox playtest` plays a Godot 3.6 game with its X11 runtime under Xvfb (Mesa llvmpipe): scenario input goes
through the game's own input handlers, the adapter records frames, probe states and scene facts. The quality gate
turns that into a mandatory functional check and an advisory visual-completeness check. Nothing here proves anything
about the console."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from app import quality as qa
from test_xbox_engines import ENGINE, TEMPLATE, cli, godot_home, load, TOOL

ROOT = Path(__file__).resolve().parents[2]
SMOKE = ENGINE / "playtest" / "smoke.json"
ADAPTER = ENGINE / "playtest" / "nova_playtest.gd"

needs_render = pytest.mark.skipif(
    not ((godot_home() / "godot-render").exists() and shutil.which("xvfb-run")) and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
    reason="Godot's X11 runtime or xvfb-run not installed (CI installs both and sets NOVA_GODOT_REQUIRED=1)")


# ── pins and scenario format ───────────────────────────────────────────────────────────────────────────────────────
def test_the_x11_runtime_is_pinned_next_to_the_editor():
    spec = json.loads((ENGINE / "engine.json").read_text())
    r = spec["downloads"]["renderer"]
    assert r["url"].endswith("/3.6-stable/Godot_v3.6-stable_x11.64.zip") and len(r["sha512"]) == 128
    assert r["install_as"] == "godot-render" and "Never packaged" in r["note"]
    fetch = (ENGINE / "fetch.py").read_text()
    assert 'binary("renderer")' in fetch and "SHA-512 mismatch" in fetch


def test_default_smoke_scenario_only_uses_known_steps():
    sc = json.loads(SMOKE.read_text())
    known = {"wait", "button", "stick", "trigger", "shot", "snap", "expect", "scene", "call", "quit"}
    assert sc["default"] is True and sc["steps"]
    for st in sc["steps"]:
        assert set(st) & known, st
    adapter = ADAPTER.read_text()
    for step in ("\"button\"", "\"stick\"", "\"trigger\"", "\"shot\"", "\"expect\""):
        assert step in adapter
    # The adapter must use Godot 3 APIs only (Viewport.gui_get_focus_owner is Godot 4).
    assert "gui_get_focus_owner(" not in adapter and "get_focus_owner()" in adapter


def test_playtest_problems_list_every_failure_kind():
    xb = load(TOOL, "nova_xbox_pt")
    rep = {"done": True, "expects": [{"name": "A starts", "ok": False, "value": "False"}],
           "shots": [{"name": "boot", "image": {"blank": True}}]}
    probs = xb.playtest_problems(rep, ["SCRIPT ERROR: Invalid get index"])
    assert any("A starts" in p for p in probs) and any("blank" in p for p in probs) and any("runtime error" in p for p in probs)
    assert xb.playtest_problems({"done": False, "stopped": "timeout"}, [])[0].startswith("scenario did not finish")
    assert xb.playtest_problems({"done": True, "expects": [], "shots": []}, []) == []


# ── quality gate ───────────────────────────────────────────────────────────────────────────────────────────────────
def facts(playtest):
    return {"ran": True, "project": ".", "package": "G_1.0.0.1_x64.msix",
            "tests": {"ok": True, "ran": True, "passed": 75, "total": 75},
            "playtest": playtest,
            "build": {"ok": True, "stage": "packaged", "compiler": "godot 3.6", "version": "1.0.0.1",
                      "audit": {"ok": True, "dlls": [], "problems": []}, "package_bytes": 1000}}


RICH = {"imported_meshes": 36, "primitive_meshes": 49, "textured_materials": 74, "skeletons": 5,
        "animations_playing": 4, "lights": 18}
GREY = {"imported_meshes": 0, "primitive_meshes": 73, "textured_materials": 0, "skeletons": 0, "lights": 3}


def test_a_passing_playtest_is_a_mandatory_pass_and_visuals_are_advisory():
    cl = qa.build_checklist("Build a first-person shooter for the Xbox with a pause menu")
    pt = {"ok": True, "ran": True, "default": False,
          "scenarios": [{"scenario": "combat.json", "ok": True, "problems": [], "scene": RICH,
                         "expects": ["PASS LT enters aim down sights", "PASS RT fires while LT is held"]}]}
    v = qa.judge(cl, {}, {"xbox": facts(pt)}, "COMPLETE", xbox=True)
    st = {c["id"]: c for c in v["checks"]}
    assert st["xbox_playtest"]["status"] == "passed" and st["xbox_playtest"]["mandatory"]
    assert "2/2 expectations" in st["xbox_playtest"]["detail"]
    assert st["xbox_visual"]["status"] == "passed" and not st["xbox_visual"]["mandatory"]
    assert "36 imported" in st["xbox_visual"]["detail"] and "5 rigs" in st["xbox_visual"]["detail"]


def test_a_failed_expectation_fails_delivery_and_a_greybox_only_warns():
    cl = qa.build_checklist("Build a first-person shooter for the Xbox with a pause menu")
    pt = {"ok": False, "ran": True, "scenarios": [{"scenario": "combat.json", "ok": False, "scene": GREY,
                                                     "problems": ["expectation failed: RT fires while LT is held (got 0)"],
                                                     "expects": ["FAIL RT fires while LT is held"]}]}
    v = qa.judge(cl, {}, {"xbox": facts(pt)}, "COMPLETE", xbox=True)
    assert v["delivery"] == "failed" and "xbox_playtest" in v["failed"] and v["correctable"]
    vis = next(c for c in v["checks"] if c["id"] == "xbox_visual")
    assert vis["status"] == "warning" and vis["detail"].startswith("greybox")
    pt = {"ok": True, "ran": True, "default": True, "scenarios": [{"scenario": "smoke.json", "ok": True, "problems": [],
                                                                     "scene": GREY, "expects": []}]}
    v = qa.judge(cl, {}, {"xbox": facts(pt)}, "COMPLETE", xbox=True)
    assert "xbox_visual" not in v["failed"] and "default smoke run" in next(
        c for c in v["checks"] if c["id"] == "xbox_playtest")["detail"]


def test_a_playtest_that_could_not_run_is_a_blocker_never_a_pass():
    cl = qa.build_checklist("Build a first-person shooter for the Xbox with a pause menu")
    pt = {"ok": None, "ran": False, "detail": "the rendered playtest needs Godot 3.6 (editor ok), its X11 runtime (missing)"}
    v = qa.judge({"criteria": [], "needs": cl["needs"]}, {}, {"xbox": facts(pt)}, "COMPLETE", xbox=True)
    assert v["delivery"] == "unverified" and any("X11 runtime" in b for b in v["blockers"]) and not v["correctable"]


def test_kit_games_without_a_playtest_keep_their_checks():
    f = facts(None)
    del f["playtest"]
    cl = qa.build_checklist("Build a first-person game for the Xbox with a pause menu shown on screen")
    v = qa.judge(cl, {}, {"xbox": f}, "COMPLETE", xbox=True)
    assert "xbox_playtest" not in {c["id"] for c in v["checks"]}


def test_the_runner_plays_godot_games_before_building():
    src = (ROOT / "agent" / "runner.py").read_text()
    i, j = src.index('res["tests"] = call(["test", proj]'), src.index('build = call(["build", proj')
    assert '"playtest", proj, "--out"' in src[i:j] and 'doc.get("engine") == "godot3"' in src[i:j]


# ── the real thing ─────────────────────────────────────────────────────────────────────────────────────────────────
@needs_render
def test_proving_ground_is_played_by_the_default_smoke_run(tmp_path):
    code, res = cli("playtest", str(TEMPLATE), "--out", str(tmp_path / "pt"),
                    env_extra={"NOVA_GODOT_HOME": str(godot_home())})
    assert res.get("ran") is True, res
    assert res["default"] is True and code == 0 and res["ok"], json.dumps(res)[:3000]
    sc = res["scenarios"][0]
    assert sc["frames"] and sc["scene"]["imported_meshes"] > 0 and sc["scene"]["textured_materials"] > 0
    report = json.loads(Path(sc["report"]).read_text())
    assert [s["name"] for s in report["shots"]][:2] == ["boot", "after-a"]
    assert all(not s["image"]["blank"] for s in report["shots"])
    assert (tmp_path / "pt" / "summary.json").is_file()


@needs_render
def test_a_script_error_during_play_fails_the_playtest(tmp_path):
    game = tmp_path / "broken"
    shutil.copytree(TEMPLATE, game, ignore=shutil.ignore_patterns(".import", "*.import"))
    cfg = json.loads((game / "nova-xbox.json").read_text())
    cfg["godot"].pop("native", None)
    (game / "nova-xbox.json").write_text(json.dumps(cfg))
    (game / "game" / "broken.gd").write_text("extends Node\n\nfunc _process(_d):\n\tvar n = null\n\tn.explode()\n")
    pg = (game / "game" / "project.godot").read_text()
    line = 'Broken="*res://broken.gd"'
    pg = pg.replace("[autoload]\n", f"[autoload]\n\n{line}\n", 1) if "[autoload]\n" in pg else pg + f"\n[autoload]\n\n{line}\n"
    (game / "game" / "project.godot").write_text(pg)
    code, res = cli("playtest", str(game), "--out", str(tmp_path / "pt"), env_extra={"NOVA_GODOT_HOME": str(godot_home())})
    assert res.get("ran") is True and res["ok"] is False and code == 1
    assert any("runtime error" in p for p in res["scenarios"][0]["problems"])
