"""Game feel & runtime integrity (docs/GAME-FEEL.md): the nova-game-feel skill and its Godot 3.6 library, verified
lessons with eight fields, contextual activation, the playtest's integrity sampling, the quality gate's
xbox_runtime_integrity (mandatory) and xbox_audio (advisory) checks, and `nova-assets audio` measurements."""
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from app import gamecraft
from app import quality as qa
from app import workflow as wf
from app.knowledge import Knowledge
from test_xbox_engines import TEMPLATE, TOOL, cli, godot_home, load
from test_xbox_playtest import facts, needs_render, RICH

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "agent" / "skills" / "nova-game-feel"
ASSETS = ROOT / "agent" / "nova-assets"
SHOOTER = "Build a first-person shooter for the Xbox with a drivable truck, footsteps and a pause menu."

needs_godot = pytest.mark.skipif(not (godot_home() / "godot").exists() and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
                                 reason="Godot 3.6 not installed (CI sets NOVA_GODOT_REQUIRED=1)")
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
                                  reason="ffmpeg not installed (CI installs it with the Godot runtime)")


# ── skill, lessons, activation ─────────────────────────────────────────────────────────────────────────────────────
def test_skill_files_and_registry():
    md = (SKILL / "SKILL.md").read_text()
    assert md.startswith("---\nname: nova-game-feel\n")
    for f in ("lib/fps_motor.gd", "lib/audio.gd", "lib/integrity_monitor.gd", "templates/playtest-soak.json", "REFERENCES.md"):
        assert (SKILL / f).is_file(), f
    assert "integrity before polish" in md.lower() and "nova-assets audio" in md
    soak = json.loads((SKILL / "templates" / "playtest-soak.json").read_text())
    assert soak["integrity"]["floor_y"] == -0.05 and sum(1 for s in soak["steps"] if "shot" in s) >= 6
    assert "nova-game-feel" in wf.skill_ids()
    a = (ROOT / "autopilot" / "app" / "intelligence" / "skills-registry.json").read_bytes()
    assert a == (ROOT / "docs" / "intelligence" / "skills-registry.json").read_bytes()
    w = (ROOT / "autopilot" / "app" / "intelligence" / "workflow.json").read_bytes()
    assert w == (ROOT / "docs" / "intelligence" / "workflow.json").read_bytes()


def test_verified_lessons_carry_eight_fields_and_no_speculation():
    data = gamecraft.load()
    verified = [x for x in data["lessons"] if x.get("verified")]
    assert len(verified) >= 10
    for les in verified:
        for f in gamecraft.VERIFIED_FIELDS:
            assert isinstance(les.get(f), str) and len(les[f]) > 10, (les["id"], f)
        assert "Godot 3.6" in les["engine"]
        text = " ".join(les[f] for f in gamecraft.VERIFIED_FIELDS).lower()
        for word in ("hypothes", "probably", "might be", "we think", "unconfirmed"):
            assert word not in text, (les["id"], word)
        assert any(ch.isdigit() for ch in les["runtime_evidence"]), les["id"]     # numbers, not impressions
    ids = {x["id"] for x in verified}
    assert {"floor-contact-flicker", "viewmodel-into-camera", "ads-sight-occludes", "vehicle-rider-collision",
            "fullscreen-damage-tint", "pause-process-parent", "export-drops-json", "audio-unmeasured-mix"} <= ids


def test_lesson_knowledge_text_leads_with_the_pattern(rig):
    k = Knowledge(rig().db)
    gamecraft.seed(k)
    row = k.db.one("SELECT * FROM knowledge WHERE source=?", (gamecraft.SOURCE + "floor-contact-flicker",))
    assert row["body"].startswith("Do: Apply gravity every physics step")
    for label in ("Cause (verified):", "Wrong assumption:", "Regression test:", "Engine:", "Evidence:"):
        assert label in row["body"]
    titles = [r["title"] for r in gamecraft.lessons_for(k, "the truck vehicle sinks through the floor after respawn", limit=8)]
    assert any("vehicle" in t.lower() for t in titles)


def test_game_feel_is_activated_by_context():
    w = wf.classify(SHOOTER, 3, True, ttype="xbox")
    assert "nova-game-feel" in w["skills"] and "nova-gamecraft" in w["skills"]
    quiz = wf.classify("A trivia quiz game with a title screen and a high-score table", 3, True, ttype="xbox")
    assert "nova-game-feel" not in quiz["skills"]
    assert wf.contextual_skills("a web page about cars", "bugfix") == []
    assert "nova-game-feel" in gamecraft.prompt_section(SHOOTER)
    assert "nova-game-feel" not in gamecraft.prompt_section("A trivia quiz game with a title screen")


# ── nova-xbox: presets and integrity problems ──────────────────────────────────────────────────────────────────────
def test_godot_export_keeps_json_data_files():
    xb = load(TOOL, "nova_xbox_gf")
    p = xb.load_project(TEMPLATE)
    assert 'include_filter="*.json"' in xb.godot_presets(p, "1.0.0.0")
    p["godot"]["include"] = ["*.json", "*.txt"]
    assert 'include_filter="*.json,*.txt"' in xb.godot_presets(p, "1.0.0.0")


def test_integrity_problems_from_the_playtest_report():
    xb = load(TOOL, "nova_xbox_gf2")
    clean = {"player_seen": True, "alive_frames": 900, "below_floor_frames": 0, "camera_in_solid_frames": 1,
             "eye_out_of_range_frames": 0, "first": {}, "settings": {}}
    assert xb.integrity_problems(clean) == []                       # one grazing frame is tolerated
    bad = dict(clean, below_floor_frames=40, camera_in_solid_frames=9, floor_limit=-10.0,
               first={"below_floor_frames": {"frame": 311, "at": [3.0, -12.0, 4.0]}})
    probs = xb.integrity_problems(bad)
    assert len(probs) == 2 and all(p.startswith("integrity:") for p in probs) and "frame 311" in probs[0]
    assert xb.integrity_problems({"player_seen": False}) == [] and xb.integrity_problems(None) == []
    rep = {"done": True, "expects": [], "shots": [], "integrity": bad}
    assert sum(p.startswith("integrity:") for p in xb.playtest_problems(rep, [])) == 2


# ── quality gate ───────────────────────────────────────────────────────────────────────────────────────────────────
def _scenario(integrity, problems=()):
    return {"scenario": "soak.json", "ok": not problems, "problems": list(problems), "scene": RICH,
            "expects": ["PASS player travelled"], "integrity": integrity}


def test_runtime_integrity_is_mandatory_and_separate_from_playability():
    cl = qa.build_checklist("Build a first-person shooter for the Xbox with a pause menu")
    good = {"player_seen": True, "alive_frames": 3000, "max_same_sound_per_frame": 1, "settings": {}}
    v = qa.judge(cl, {}, {"xbox": facts({"ok": True, "ran": True, "scenarios": [_scenario(good)]})}, "COMPLETE", xbox=True)
    st = {c["id"]: c for c in v["checks"]}
    assert st["xbox_runtime_integrity"]["status"] == "passed" and st["xbox_runtime_integrity"]["mandatory"]
    assert "3000 physics frames" in st["xbox_runtime_integrity"]["detail"] and "not the console" in st["xbox_runtime_integrity"]["detail"]
    fell = "integrity: the player was below the floor (y < -0.05) for 40 physics frames"
    v = qa.judge(cl, {}, {"xbox": facts({"ok": False, "ran": True, "scenarios": [_scenario(good, [fell])]})}, "COMPLETE", xbox=True)
    st = {c["id"]: c for c in v["checks"]}
    assert st["xbox_runtime_integrity"]["status"] == "failed" and "xbox_runtime_integrity" in v["failed"]
    assert st["xbox_playtest"]["status"] == "passed"               # reported once, under integrity
    assert v["delivery"] == "failed"


def test_integrity_not_measured_is_a_warning_never_a_pass():
    cl = qa.build_checklist("Build a puzzle game for the Xbox")
    unseen = {"player_seen": False, "alive_frames": 0, "settings": {}}
    v = qa.judge(cl, {}, {"xbox": facts({"ok": True, "ran": True, "scenarios": [_scenario(unseen)]})}, "COMPLETE", xbox=True)
    c = next(c for c in v["checks"] if c["id"] == "xbox_runtime_integrity")
    assert c["status"] == "warning" and not c["mandatory"] and "not measured" in c["detail"]
    v = qa.judge(cl, {}, {"xbox": facts({"ok": True, "ran": True, "scenarios": [_scenario(None)]})}, "COMPLETE", xbox=True)
    assert "xbox_runtime_integrity" not in {c["id"] for c in v["checks"]}


def test_audio_measurements_are_advisory_and_never_judge_the_mix():
    cl = qa.build_checklist("Build a first-person shooter for the Xbox")
    pt = {"ok": True, "ran": True, "scenarios": [_scenario({"player_seen": True, "alive_frames": 10, "settings": {},
                                                           "max_same_sound_per_frame": 8, "worst_sound": "impact.ogg"})]}
    f = facts(pt)
    f["audio"] = {"ran": True, "ok": True, "files": 12, "flagged_count": 1, "level_table": "",
                  "flagged": [{"file": "assets/walk.ogg", "flags": ["very quiet (-38.1 dB): …"]}]}
    v = qa.judge(cl, {}, {"xbox": f}, "COMPLETE", xbox=True)
    a = next(c for c in v["checks"] if c["id"] == "xbox_audio")
    assert a["status"] == "warning" and not a["mandatory"] and "xbox_audio" not in v["failed"]
    assert "walk.ogg" in a["detail"] and "impact.ogg started 8×" in a["detail"] and "no measured level table" in a["detail"]
    assert "A person must listen" in a["detail"]
    f["audio"] = {"ran": True, "ok": True, "files": 12, "flagged_count": 0, "flagged": [], "level_table": "game/assets/audio_levels.json"}
    pt["scenarios"][0]["integrity"]["max_same_sound_per_frame"] = 1
    a = next(c for c in qa.judge(cl, {}, {"xbox": f}, "COMPLETE", xbox=True)["checks"] if c["id"] == "xbox_audio")
    assert a["status"] == "passed" and "not a judgement of the mix" in a["label"]


def test_the_runner_measures_audio_and_forwards_integrity():
    src = (ROOT / "agent" / "runner.py").read_text()
    assert 'res["audio"] = audio_facts(proj, benv)' in src and '"renderer", "integrity")' in src
    assert '"audio", *sorted(files)[:400]' in src


# ── nova-assets audio (ffmpeg) ─────────────────────────────────────────────────────────────────────────────────────
def _tone(path: Path, seconds: float, amp: float, rate: int = 44100):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(seconds * rate)
        w.writeframes(b"".join(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(n)))


@needs_ffmpeg
def test_nova_assets_audio_measures_files_and_writes_a_level_table(tmp_path):
    snd = tmp_path / "game" / "assets" / "sfx"
    snd.mkdir(parents=True)
    _tone(snd / "loud.wav", 0.6, 0.5)
    _tone(snd / "quiet.wav", 0.6, 0.004)
    _tone(snd / "silent.wav", 0.6, 0.0)
    _tone(snd / "click.wav", 0.03, 0.5)
    table = tmp_path / "game" / "assets" / "audio_levels.json"
    p = subprocess.run([sys.executable, str(ASSETS), "--json", "audio", str(snd), "--write", str(table)],
                       capture_output=True, text=True, timeout=120)
    res = json.loads(p.stdout)
    rows = {Path(r["path"]).name: r for r in res["sounds"]}
    assert res["files"] == 4 and "not taste" in res["note"]
    assert rows["loud.wav"]["flags"] == [] and rows["loud.wav"]["peak_db"] > -8
    assert any(f.startswith("very quiet") for f in rows["quiet.wav"]["flags"])
    assert any(f.startswith("silent") for f in rows["silent.wav"]["flags"])
    assert any(f.startswith("very short") for f in rows["click.wav"]["flags"])
    saved = json.loads(table.read_text())
    assert saved["tool"].startswith("nova-assets audio") and "sfx/loud.wav" in saved["levels"]
    assert saved["levels"]["sfx/loud.wav"]["level"] > saved["levels"]["sfx/quiet.wav"]["level"] + 30


def test_nova_assets_refuses_a_second_ledger_in_a_subfolder(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "assets.lock.json").write_text('{"version": 1, "files": []}\n')
    sub = tmp_path / "game"
    sub.mkdir()
    p = subprocess.run([sys.executable, str(ASSETS), "--json", "import", "kenney-rpg-audio", "OGG/footstep00.ogg",
                        "--project", str(sub), "--to", "assets"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 2 and "already records this project's assets" in p.stdout + p.stderr
    assert not (sub / "assets.lock.json").exists()


# ── the library in real Godot 3.6 ──────────────────────────────────────────────────────────────────────────────────
LIB_TEST = """extends SceneTree
const FpsMotor = preload("res://lib/fps_motor.gd")
const Audio = preload("res://lib/audio.gd")
const Monitor = preload("res://lib/integrity_monitor.gd")

var body: KinematicBody
var motor
var audio
var mon
var frame := 0
var ok := {}

func _init():
	var floor_body := StaticBody.new()
	var fs := CollisionShape.new()
	var box := BoxShape.new()
	box.extents = Vector3(20, 0.5, 20)
	fs.shape = box
	floor_body.add_child(fs)
	floor_body.translation = Vector3(0, -0.5, 0)
	root.add_child(floor_body)
	body = KinematicBody.new()
	motor = FpsMotor.new()
	motor.add_capsule(body)
	var cam := Camera.new()
	cam.translation = Vector3(0, 1.62, 0)
	body.add_child(cam)
	root.add_child(body)
	body.global_transform.origin = Vector3(0, 0.3, 0)
	mon = Monitor.new()
	mon.setup(body, {"floor_y": -0.05, "eye_min": 1.0, "eye_max": 1.8})
	root.add_child(mon)
	Audio.setup_buses()
	audio = Audio.new()
	root.add_child(audio)

func _iteration(dt):
	frame += 1
	var jump := frame > 120 and frame % 60 == 0
	motor.step(body, Vector3(0.0, 0, -1.0) if frame > 200 and frame < 260 else Vector3.ZERO, jump, dt)
	if frame == 100:
		motor.stats["steps"] = 0
		motor.stats["floor_steps"] = 0
	if frame == 118:
		ok["floor"] = float(motor.stats["floor_steps"]) / max(1.0, float(motor.stats["steps"])) >= 0.999
		ok["rest"] = abs(body.global_transform.origin.y) < 0.05
	if frame == 400:
		ok["jumps"] = motor.stats["jumps"] == motor.stats["jump_requests"] and motor.stats["jumps"] >= 4
		ok["capsule"] = abs(body.get_node("Capsule").rotation.x + PI / 2.0) < 0.001
		ok["clean"] = mon.problems().empty() and mon.frames > 300
		var buses := true
		for b in Audio.BUSES:
			buses = buses and AudioServer.get_bus_index(b) >= 0
		ok["buses"] = buses
		var s := AudioStreamSample.new()
		s.format = AudioStreamSample.FORMAT_16_BITS
		s.mix_rate = 22050
		var data := PoolByteArray()
		data.resize(22050)
		s.data = data
		ResourceSaver.save("user://beep.tres", s)
		audio.levels = {"user://beep.tres": {"level": -20.0}}
		audio.define("beep", {"streams": ["user://beep.tres"], "bus": "Impacts", "level": -18.0, "voices": 2})
		for i in range(5):
			audio.play("beep")
		ok["suppressed"] = audio.stats["played"].get("beep", 0) == 1 and audio.stats["suppressed"] == 4
		body.global_transform.origin = Vector3(0, -3.0, 0)     # a defect the monitor must report
	if frame == 403:
		ok["detects"] = mon.counts["below_floor"] > 0 and not mon.problems().empty()
		var n := 0
		for k in ok.keys():
			if ok[k]:
				n += 1
		print("GAMEFEEL %d/%d %s" % [n, ok.size(), str(ok)])
		quit(0 if n == ok.size() else 1)
		return true
	return false
"""


@needs_godot
def test_the_game_feel_library_runs_in_godot_3_6(tmp_path):
    proj = tmp_path / "p"
    shutil.copytree(SKILL / "lib", proj / "lib")
    (proj / "project.godot").write_text("config_version=4\n\n[application]\n\nconfig/name=\"feeltest\"\n")
    (proj / "run.gd").write_text(LIB_TEST)
    p = subprocess.run([str(godot_home() / "godot"), "--no-window", "--path", str(proj), "--script", "res://run.gd"],
                       capture_output=True, text=True, timeout=180, env={**os.environ, "HOME": str(tmp_path)})
    out = p.stdout + p.stderr
    assert "GAMEFEEL 8/8" in out, out[-3000:]
    assert "SCRIPT ERROR" not in out


FALLER = """extends Node
# Test fixture: a player that stands, then drops out of the world (the defect class the playtest must catch).
var body: KinematicBody
var f := 0

func _ready():
	body = KinematicBody.new()
	body.add_to_group("player")
	var cs := CollisionShape.new()
	var sh := SphereShape.new()
	sh.radius = 0.3
	cs.shape = sh
	body.add_child(cs)
	add_child(body)
	body.global_transform.origin = Vector3(500, 50, 500)

func nova_state():
	return {"alive": true}

func _physics_process(_d):
	f += 1
	if f > 90:
		body.global_transform.origin = Vector3(500, 20, 500)
"""


@needs_render
def test_the_playtest_reports_a_player_falling_out_of_the_world(tmp_path):
    game = tmp_path / "faller"
    shutil.copytree(TEMPLATE, game, ignore=shutil.ignore_patterns(".import", "*.import"))
    cfg = json.loads((game / "nova-xbox.json").read_text())
    cfg["godot"].pop("native", None)
    (game / "nova-xbox.json").write_text(json.dumps(cfg))
    (game / "game" / "faller.gd").write_text(FALLER)
    pg = (game / "game" / "project.godot").read_text()
    line = 'Faller="*res://faller.gd"'
    pg = pg.replace("[autoload]\n", f"[autoload]\n\n{line}\n", 1) if "[autoload]\n" in pg else pg + f"\n[autoload]\n\n{line}\n"
    (game / "game" / "project.godot").write_text(pg)
    code, res = cli("playtest", str(game), "--out", str(tmp_path / "pt"), env_extra={"NOVA_GODOT_HOME": str(godot_home())})
    assert res.get("ran") is True and res["ok"] is False and code == 1
    sc = res["scenarios"][0]
    ig = sc["integrity"]
    assert ig["player_seen"] and ig["below_floor_frames"] > 0 and ig["start_y"] == 50.0
    assert any(p.startswith("integrity: the player was below the floor") for p in sc["problems"])


# ── transfer evaluation: game-feel block (separate from the 100-point score) ───────────────────────────────────────
def test_evaluation_reports_game_feel_separately():
    from test_gamecraft import FakeAgent, _tool
    passed = lambda cid, **k: {"id": cid, "status": "passed", "detail": "", **k}   # noqa: E731
    checks = [passed("xbox_playtest"), passed("xbox_runtime_integrity"),
              {"id": "xbox_audio", "status": "warning", "detail": "1 file very quiet", "mandatory": False}]
    events = [_tool("skill", name="nova-game-feel"), _tool("bash", command="nova-assets audio game/assets --write game/assets/audio_levels.json")]
    ev = gamecraft.evaluate(FakeAgent(checks, events), 7)
    assert ev["game_feel"]["score"] == ev["game_feel"]["max_score"] == 20
    assert ev["max_score"] == 100 and ev["score"] == 35          # playtest + delivery: the original scorecard is unchanged
    bad = [dict(c, status="failed") if c["id"] == "xbox_runtime_integrity" else c for c in checks]
    ev = gamecraft.evaluate(FakeAgent(bad, []), 7)
    assert ev["game_feel"]["earned"] == {"runtime_integrity": False, "skill_game_feel": False, "measured_audio": False,
                                         "audio_check": True}


def test_ragdoll_joint_lesson_is_found_for_ragdoll_requests_only(rig):
    k = Knowledge(rig().db)
    gamecraft.seed(k)
    ids = lambda text: [r["source"].rsplit(":", 1)[-1] for r in gamecraft.lessons_for(k, text, limit=8)]
    assert "joint-placed-before-bodies" in ids("my ragdoll limbs stretch apart when the character is hit")
    assert "joint-placed-before-bodies" not in ids("a trivia quiz with a high-score table")
