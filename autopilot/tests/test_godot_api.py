"""Godot 3.6 API knowledge (docs/GODOT-API.md): the index comes from the pinned engine's ClassDB, the checker flags what
Godot 3.6 cannot run with the 3.6 replacement, and it stays quiet on real Godot 3 games (no false alarms)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-xbox"
API = ROOT / "agent" / "xbox" / "engines" / "godot3" / "api"

spec = importlib.util.spec_from_file_location("nova_godot_api_t", API / "godot_api.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

GODOT = Path(os.environ.get("NOVA_GODOT_HOME", "/opt/godot")) / "godot"
needs_godot = pytest.mark.skipif(not GODOT.exists() and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
                                 reason="Godot 3.6 not installed (CI sets NOVA_GODOT_REQUIRED=1)")

# Each snippet was checked with the real engine (`godot --check-only`, Godot 3.6-stable): all but VALID fail to parse.
GODOT4 = {
    "export": ("extends Node\n@export var speed = 1.0\n", "godot4-syntax"),
    "onready": ("extends Node\n@onready var a = 1\n", "godot4-syntax"),
    "await": ("extends Node\nfunc f():\n\tawait get_tree().create_timer(1).timeout\n", "godot4-syntax"),
    "super": ("extends Node\nfunc _ready():\n\tsuper._ready()\n", "godot4-syntax"),
    "variant_hint": ("extends Node\nvar x: Variant = 1\n", "godot4-syntax"),
    "variant_ret": ("extends Node\nfunc f() -> Variant:\n\treturn 1\n", "godot4-syntax"),
    "connect_callable": ("extends Node\nfunc _ready():\n\tget_tree().connect(_on)\nfunc _on():\n\tpass\n", "godot4-syntax"),
    "node3d": ("extends Node3D\n", "godot4-class"),
    "randf_range": ("extends Node\nfunc _ready():\n\tvar x = randf_range(0, 1)\n", "godot4-function"),
    "move_noargs": ("extends KinematicBody\nfunc _physics_process(d):\n\tmove_and_slide()\n", "godot4-syntax"),
}
VALID = ("extends KinematicBody\nsignal landed(height)\nexport var speed = 1.0\nonready var c = $Camera\n"
         "const Helper = preload(\"res://helper.gd\")\nvar v := Vector3.ZERO\nvar h: Helper\n"
         "func _physics_process(d):\n\tv = move_and_slide(v, Vector3.UP)\n\tposition = Vector3(1, 2, 3)  # 3.6 alias\n"
         "\tvar n = AudioServer.get_bus_count()\n\temit_signal(\"landed\", 1.0)\n"
         "\tyield(get_tree().create_timer(1.0), \"timeout\")\n\tvar s = \"await super @export\"  # text only\n")


def write(tmp: Path, cases: dict) -> list:
    out = []
    for name, src in cases.items():
        f = tmp / f"{name}.gd"
        f.write_text(src)
        out.append(str(f))
    return out


def test_every_godot4_mistake_is_reported_with_the_godot3_way(tmp_path):
    files = write(tmp_path, {k: v[0] for k, v in GODOT4.items()})
    r = g.check(files, root=str(tmp_path))
    assert not r["ok"]
    by_file = {}
    for p in r["problems"]:
        by_file.setdefault(p["file"], []).append(p)
    for name, (_, kind) in GODOT4.items():
        hits = [p for p in by_file.get(f"{name}.gd", []) if p["severity"] == "error"]
        assert hits and hits[0]["kind"] == kind and hits[0]["use"], name
    use = {p["file"]: p["use"] for p in r["problems"]}
    assert use["node3d.gd"] == "Spatial" and use["randf_range.gd"].startswith("rand_range")
    assert "yield(" in use["await.gd"] and "move_and_slide(velocity" in use["move_noargs.gd"]


def test_valid_godot3_code_and_every_shipped_game_have_no_false_alarms(tmp_path):
    files = write(tmp_path, {"valid": VALID})
    assert g.check(files)["problems"] == []
    shipped = sorted(str(f) for f in list((ROOT / "agent" / "xbox").rglob("*.gd")) + list((ROOT / "agent" / "skills").rglob("*.gd")))
    assert len(shipped) >= 10
    r = g.check(shipped, root=str(ROOT))
    assert r["problems"] == [], r["problems"][:5]


def test_the_index_is_the_engine_classdb_and_the_godot4_tables_agree_with_it():
    api = g.load()
    assert len(api) >= 700 and api["KinematicBody"]["inherits"] == "PhysicsBody"
    assert api["Generic6DOFJoint"]["methods"]["set_param_x"] == "(param: int, value: float) -> void"
    assert g.has_method(api, "AudioServer", "get_bus_count")       # property accessors count as methods
    assert g.has_member(api, "Spatial", "global_position")          # 3.6 added the 2D-style aliases
    gd = api["@GDScript"]["methods"]
    assert "rand_range" in gd and "randf_range" not in gd
    for k, v in g.GODOT4_CLASSES.items():
        assert k not in api, k
        if v.isidentifier():
            assert v in api or v in g.BUILTIN_TYPES, (k, v)
    assert not [k for k in g.GODOT4_FUNCS if k in gd]
    assert not [k for k in g.GODOT4_METHODS if any(k in e["methods"] for e in api.values())]
    assert "Node3D: not a Godot 3.6 class (use Spatial)" == g.show("Node3D", api)
    assert "move_and_slide(linear_velocity: Vector3" in g.show("KinematicBody.move_and_slide", api)
    assert "did you mean instance()" in g.show("PackedScene.instantiate", api)


def cli(*args, env=None):
    e = dict(os.environ, NOVA_XBOX_PYTHON=sys.executable, **(env or {}))
    p = subprocess.run([sys.executable, str(TOOL), "--json", *args], capture_output=True, text=True, timeout=600, env=e)
    return p.returncode, json.loads(p.stdout[p.stdout.index("{"):])


def test_cli_and_nova_xbox_test_stop_on_godot4_code_before_the_engine_runs(tmp_path):
    code, r = cli("api", "show", "Node3D")
    assert code == 0 and r["ok"] is False and "Spatial" in r["text"]
    proj = tmp_path / "game"
    (proj / "game" / "tests").mkdir(parents=True)
    (proj / "nova-xbox.json").write_text(json.dumps({"engine": "godot3", "name": "ApiTest", "version": "1.0.0",
                                                    "godot": {"project": "game", "tests": "res://tests/run.gd"}}))
    (proj / "game" / "project.godot").write_text("config_version=4\n")
    (proj / "game" / "player.gd").write_text(GODOT4["node3d"][0] + "@onready var cam = $Camera\n")
    code, r = cli("api", "check", str(proj))
    assert code == 1 and r["errors"] == 2
    # no engine needed: the API check runs before the engine is looked for
    code, r = cli("test", str(proj), env={"NOVA_GODOT_HOME": str(tmp_path / "none")})
    assert code == 1 and r["stage"] == "api" and "Node3D → use Spatial" in r["log"]


@needs_godot
def test_ci_the_committed_index_matches_the_pinned_engine_and_its_parser_agrees(tmp_path):
    code, r = cli("api", "index", "--verify")
    assert code == 0 and r["ok"], r
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "project.godot").write_text("config_version=4\n")
    (proj / "helper.gd").write_text("extends Reference\n")
    files = write(proj, {**{k: v[0] for k, v in GODOT4.items()}, "valid": VALID})
    home = tmp_path / "home"
    home.mkdir()
    for f in files:
        name = Path(f).name
        p = subprocess.run([str(GODOT), "--no-window", "--path", str(proj), "--check-only", "-s", f"res://{name}"],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME=str(home)))
        parse_error = "Parse Error" in (p.stdout + p.stderr)
        assert parse_error == (name != "valid.gd"), (name, (p.stdout + p.stderr)[-400:])
    assert shutil.which(str(GODOT)) or GODOT.exists()


def test_names_that_shadow_an_engine_class_are_reported(tmp_path):
    # `const Skin = preload(...)` is a Godot 3.6 parse error ("shadows a native class"): CHAOS hit it with skin.gd
    files = write(tmp_path, {"shadow": "extends Spatial\nconst Skin = preload(\"res://skin.gd\")\nvar Camera = 1\n",
                             "fine": "extends Spatial\nconst SkinScript = preload(\"res://skin.gd\")\nvar camera = 1\n"})
    r = g.check(files, root=str(tmp_path))
    hits = [(p["file"], p["line"], p["kind"]) for p in r["problems"]]
    assert ("shadow.gd", 2, "shadows-engine-class") in hits and ("shadow.gd", 3, "shadows-engine-class") in hits
    assert not [h for h in hits if h[0] == "fine.gd"]
    assert next(p["use"] for p in r["problems"] if p["line"] == 2) == "rename it, e.g. SkinScript"


@needs_godot
def test_ci_nova_xbox_test_stops_at_the_engine_parser_instead_of_hanging(tmp_path):
    """A parse error the static check cannot see (a typed return mismatch) makes Godot 3.6's headless tests wait until
    their timeout; the parse stage reports it in seconds, naming the file."""
    proj = tmp_path / "game"
    (proj / "game" / "tests").mkdir(parents=True)
    (proj / "nova-xbox.json").write_text(json.dumps({"engine": "godot3", "name": "ParseTest", "version": "1.0.0",
                                                    "godot": {"project": "game", "tests": "res://tests/run.gd"}}))
    (proj / "game" / "project.godot").write_text("config_version=4\n")
    (proj / "game" / "rig.gd").write_text("extends Spatial\nfunc find_rig() -> Skeleton:\n\tvar n: Node = self\n\treturn n\n")
    (proj / "game" / "tests" / "run.gd").write_text("extends SceneTree\nfunc _init():\n\tprint(\"1/1 checks passed\")\n\tquit(0)\n")
    code, r = cli("api", "check", str(proj))
    assert code == 0 and r["errors"] == 0                     # invisible to the static check
    code, r = cli("test", str(proj))
    assert code == 1 and r["stage"] == "parse" and r["bad"] == ["res://rig.gd"], r
    (proj / "game" / "rig.gd").write_text("extends Spatial\nfunc find_rig() -> Spatial:\n\treturn self\n")
    code, r = cli("test", str(proj))
    assert code == 0 and r["ok"] and r["passed"] == 1, r
