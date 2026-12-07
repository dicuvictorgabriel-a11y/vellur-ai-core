"""The relay's Unity development host module (static/xbox-relay/nova_unity_host.py) with REAL git processes and a
local bare "GitHub" repository. Unity itself is replaced by a fake `uloop` executable that answers like Unity CLI Loop
3.x; nothing here proves anything about the owner's real Unity Editor (that needs their PC)."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1] / "app" / "static" / "xbox-relay"


def load(name):
    spec = importlib.util.spec_from_file_location(name, KIT / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


host_mod = load("nova_unity_host")

FAKE_ULOOP = r"""#!/usr/bin/env python3
import json, os, sys, pathlib
a = sys.argv[1:]
log = pathlib.Path(os.environ["ULOOP_LOG"]); log.open("a").write(json.dumps({"cwd": os.getcwd(), "args": a,
    "selfupdate_off": os.environ.get("ULOOP_DISABLE_SELF_UPDATE")}) + "\n")
if a == ["-v"]: print("3.38.1"); sys.exit(0)
if a == ["status"]:
    st = os.environ.get("ULOOP_STATE", "Ready"); print(json.dumps({"State": st})); sys.exit(0 if st == "Ready" else 1)
if a[0] == "compile":
    bad = pathlib.Path("Assets/Scripts/Boat.cs").read_text().count("BROKEN")
    if bad:
        print(json.dumps({"Success": False, "Errors": [{"File": "Assets/Scripts/Boat.cs", "Line": 3, "Message": "CS1002: ; expected"}], "Warnings": []}))
        sys.exit(1)
    print(json.dumps({"Success": True, "Errors": [], "Warnings": [{"File": "Assets/A.cs", "Line": 1, "Message": "unused"}]})); sys.exit(0)
if a[0] == "screenshot":
    w = a[a.index("--window-name") + 1]
    p = pathlib.Path(f".uloop/outputs/{w}.png"); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + w.encode()); print(json.dumps({"ScreenshotPaths": [str(p)]})); sys.exit(0)
if a[0] == "record-video":
    if a[-1] == "stop":
        p = pathlib.Path(".uloop/outputs/Videos/rec.mp4"); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * int(os.environ.get("ULOOP_VIDEO_BYTES", "64")))
        print(json.dumps({"OutputPath": str(p.resolve())}))
    sys.exit(0)
if a[0] == "run-tests" and os.environ.get("ULOOP_PLAYTEST"):
    mode = a[a.index("--test-mode") + 1]
    out = pathlib.Path("Library/NovaPlaytest"); (out / "shots").mkdir(parents=True, exist_ok=True)
    if mode == "PlayMode":     # what the NOVA kit writes while the PlayMode tests run
        (out / "metrics.json").write_text(json.dumps({"version": 1, "metrics": {"frame_ms.p95": 14.2, "physics.nan": 0,
                                                       "combat.hitstop_ms.p50": 80, "shot.arena.black": 0.1}}))
        (out / "shots" / "arena.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"arena")
        (out / "shots" / "Bad Name.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    fail = os.environ.get("ULOOP_PLAYTEST") == "fail" and mode == "PlayMode"
    print(json.dumps({"Success": not fail, "Status": "Failed" if fail else "Passed", "TestCount": 3, "PassedCount": 2 if fail else 3,
                      "FailedCount": 1 if fail else 0, "FailedTests": [{"FullName": "Impact.Tests.Combat.HitStop", "Message": "Expected 80 but was 0",
                      "File": "Assets/Tests/PlayMode/CombatTests.cs", "Line": 42}] if fail else []}))
    sys.exit(1 if fail else 0)
if a[0] in ("launch", "control-play-mode", "get-logs", "run-tests", "clear-console"): print(json.dumps({"ok": True})); sys.exit(0)
print("unknown", file=sys.stderr); sys.exit(2)
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A bare 'GitHub' repository with a Unity-shaped project, the host folder, a fake uloop on PATH."""
    origin = tmp_path / "github" / "o" / "game.git"
    work = tmp_path / "seed"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    (work / "ProjectSettings").mkdir()
    (work / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.3.10f1\n")
    (work / "Assets" / "Scripts").mkdir(parents=True)
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat {}\n")
    (work / ".gitignore").write_text("Library/\n.uloop/\n")
    git(work, "add", "-A")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "seed")
    origin.parent.mkdir(parents=True)
    git(tmp_path, "clone", "-q", "--bare", str(work), str(origin))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    u = bindir / "uloop"
    u.write_text(FAKE_ULOOP)
    u.chmod(u.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("ULOOP_LOG", str(tmp_path / "uloop.log"))
    monkeypatch.setenv("NOVA_UNITY_HOST_ALLOW_ADMIN", "1")    # CI runs as root; the admin refusal is tested separately
    root = tmp_path / "NovaUnity"
    root.mkdir()
    # git clone https://github.com/o/game.git → the local bare repository (the owner's own Git credentials in real life)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{tmp_path / 'github'}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/")
    (work / "ProjectSettings" / "EditorBuildSettings.asset").write_text(
        "EditorBuildSettings:\n  m_Scenes:\n  - enabled: 0\n    path: Assets/Scenes/Old.unity\n    guid: 1\n"
        "  - enabled: 1\n    path: Assets/Scenes/Island.unity\n    guid: 2\n  - enabled: 1\n    path: ../evil.unity\n    guid: 3\n")
    (work / "Assets" / "Scenes").mkdir()
    for n in ("Old", "Island", "Menu"):
        (work / "Assets" / "Scenes" / f"{n}.unity").write_text("%YAML\n")
    git(work, "add", "-A")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "scenes")
    git(work, "push", "-q", str(origin), "HEAD:main")
    cfg = {"unity_host": {"enabled": True, "root": str(root), "projects": []}}
    h = host_mod.UnityHost(cfg)
    h._sleep = lambda s: None
    return h, origin, work, tmp_path


def uloop_calls(tmp):
    p = tmp / "uloop.log"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_off_by_default_and_refuses_administrator(monkeypatch, tmp_path):
    h = host_mod.UnityHost({})
    assert not h.enabled and "off" in h.run("unity_compile", {"repo": "o/game"})["detail"]
    monkeypatch.delenv("NOVA_UNITY_HOST_ALLOW_ADMIN", raising=False)
    monkeypatch.setattr(host_mod, "is_admin", lambda: True)
    h = host_mod.UnityHost({"unity_host": {"enabled": True, "root": str(tmp_path)}})
    assert "administrator" in h.run("unity_status", {})["detail"]


def test_get_open_compile_play_screenshot_and_status(pc):
    h, origin, work, tmp = pc
    r = h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    assert r["ok"], r
    d = h.checkout("o/game")
    assert (d / "Assets" / "Scripts" / "Boat.cs").is_file() and h.cfg["projects"] == ["o/game"]
    assert h.run("unity_open", {"repo": "o/game", "branch": "main"})["unity"]["cache"] == "cold"
    (d / "Library" / "ArtifactDB").mkdir(parents=True)
    assert h.run("unity_open", {"repo": "o/game", "branch": "main"})["unity"]["cache"] == "warm"     # Library kept
    c = h.run("unity_compile", {"repo": "o/game", "branch": "main"})
    assert c["ok"] and c["unity"]["messages"] == [{"severity": "warning", "file": "Assets/A.cs", "line": 1, "message": "unused"}]
    assert h.run("unity_play", {"repo": "o/game", "branch": "main"})["ok"]
    s = h.run("unity_screenshot", {"repo": "o/game", "branch": "main"})
    assert s["ok"] and s["screenshot"]
    st = h.status()
    assert st["uloop"] == "3.38.1" and st["projects"]["o/game"] == {"present": True, "library": True, "editor": "Ready",
                                                                    "scenes": ["Assets/Scenes/Island.unity"], "playing": False, "link": False}
    calls = uloop_calls(tmp)
    assert all(c["selfupdate_off"] == "1" for c in calls)
    assert not any("execute-dynamic-code" in c["args"] for c in calls)
    assert {tuple(c["args"][:1]) for c in calls} <= {("-v",), ("status",), ("launch",), ("compile",), ("control-play-mode",), ("screenshot",)}
    assert not (d / "Library" / "LastSceneManagerSetup.txt").exists()        # the Editor was already open: never touched
    assert h.run("unity_checkout", {"repo": "o/game", "branch": "main"})["detail"].startswith("up to date")


def test_try_checks_out_only_the_approved_commit_then_back_and_checkpoint(pc):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    d = h.checkout("o/game")
    # NOVA pushes the approved agent change to nova-dev/task-5
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat { BROKEN }\n")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "agent change")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", str(origin), "HEAD:refs/heads/nova-dev/task-5")
    p = {"repo": "o/game", "branch": "main", "ref": "nova-dev/task-5"}
    assert "approved" in h.run("unity_try", {**p, "ref": "main", "sha": sha})["detail"]            # only nova-dev refs
    assert "not the one" in h.run("unity_try", {**p, "sha": "0" * 40})["detail"]
    assert git(d, "rev-parse", "HEAD") != sha                                                      # nothing changed
    r = h.run("unity_try", {**p, "sha": sha})
    assert not r["ok"] and r["unity"]["sha"] == sha and r["unity"]["messages"][0]["message"] == "CS1002: ; expected"
    assert git(d, "rev-parse", "HEAD") == sha
    (d / "Assets" / "Scripts" / "Boat.cs").write_text("owner edit\n")
    assert "unsaved" in h.run("unity_back", {"repo": "o/game", "branch": "main"})["detail"]       # never overwritten
    git(d, "checkout", "--", ".")
    assert h.run("unity_back", {"repo": "o/game", "branch": "main"})["ok"]
    # the owner saves a scene and a material in the Editor; materials are protected
    (d / "Assets" / "Scenes").mkdir(exist_ok=True)
    (d / "Assets" / "Scenes" / "Main.unity").write_text("%YAML scene\n")
    (d / "Assets" / "Water.mat").write_text("mat\n")
    r = h.run("unity_checkpoint", {"repo": "o/game", "branch": "main", "protected": ["Assets/**/*.mat", "Assets/*.mat"]})
    assert not r["ok"] and r["unity"]["protected"] == ["Assets/Water.mat"]
    (d / "Assets" / "Water.mat").unlink()
    r = h.run("unity_checkpoint", {"repo": "o/game", "branch": "main", "protected": ["Assets/**/*.mat"], "message": "lighting\nrm -rf"})
    assert r["ok"], r
    assert git(origin, "rev-parse", "main") == r["unity"]["head"]
    assert git(origin, "log", "-1", "--format=%s", "main") == "lighting rm -rf"


def test_relay_cycle_sends_the_heartbeat_and_dispatches_unity_jobs(pc, monkeypatch):
    h, origin, work, tmp = pc
    relay = load("nova_xbox_relay")
    sent = []

    class Nova:
        def request(self, method, path, body=None, raw=False, timeout=60):
            sent.append((path, body))
            if path.endswith("/poll"):
                return {"jobs": [{"id": 1, "action": "unity_checkout", "unity": {"repo": "o/game", "branch": "main"}},
                                 {"id": 2, "action": "unity_shell", "unity": {"cmd": "whoami"}}], "poll_interval": 7}
            return {}

    class NoConsole:
        def __init__(self, cfg):
            pass

        def diagnose(self):
            return {"reachable": False, "detail": "no console"}

    monkeypatch.setitem(sys.modules, "openappx", type(sys)("openappx"))
    monkeypatch.setattr(relay, "save_config", lambda cfg: None)
    interval, results = relay.cycle(Nova(), {"unity_host": h.cfg}, NoConsole, host_factory=lambda cfg: h)
    assert interval == 7 and results[0]["ok"] and results[1]["detail"].startswith("unknown")
    poll = sent[0][1]
    assert poll["unity"]["enabled"] and poll["unity"]["uloop"] == "3.38.1" and str(tmp) not in json.dumps(poll)


def test_unity_setup_refuses_home_and_drive_root(tmp_path, monkeypatch):
    relay = load("nova_xbox_relay")
    saved = {}
    monkeypatch.setattr(relay, "load_config", lambda: {"nova": "x"})
    monkeypatch.setattr(relay, "save_config", lambda cfg: saved.update(cfg))
    assert relay.main(["unity-setup", "--root", str(Path.home())]) == 2 and not saved
    assert relay.main(["unity-setup", "--root", str(tmp_path / "NovaUnity")]) == 0
    assert saved["unity_host"]["enabled"] and saved["unity_host"]["root"].endswith("NovaUnity")
    assert relay.main(["unity-setup", "--off"]) == 0 and saved["unity_host"] == {"enabled": False}


def test_playable_scene_is_opened_automatically(pc, monkeypatch):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    d = h.checkout("o/game")
    monkeypatch.setenv("ULOOP_STATE", "NotRunning")
    r = h.run("unity_open", {"repo": "o/game", "branch": "main"})
    assert r["ok"] and r["unity"]["scene"] == "Assets/Scenes/Island.unity"         # first ENABLED build scene, not ../evil
    setup = (d / "Library" / "LastSceneManagerSetup.txt").read_text()
    assert "- path: Assets/Scenes/Island.unity" in setup and "isActive: 1" in setup
    r = h.run("unity_open", {"repo": "o/game", "branch": "main", "scene": "Assets/Scenes/Menu.unity"})
    assert r["unity"]["scene"] == "Assets/Scenes/Menu.unity"                       # the owner's choice
    assert h.run("unity_open", {"repo": "o/game", "branch": "main", "scene": "Assets/../../x.unity"})["unity"]["scene"] == "Assets/Scenes/Island.unity"
    r = h.run("unity_scene", {"repo": "o/game", "branch": "main", "scene": "Assets/Scenes/Menu.unity"})
    assert r["ok"] and ["launch", "-r"] in [c["args"] for c in uloop_calls(tmp)]


def test_capture_both_views_in_play_mode_and_record(pc, monkeypatch):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    r = h.run("unity_capture", {"repo": "o/game", "branch": "main", "views": ["game", "scene", "inspector"], "play": True})
    assert r["ok"] and [c["view"] for c in r["captures"]] == ["game", "scene"]
    import base64
    assert base64.b64decode(r["captures"][1]["png"]).endswith(b"Scene") and r["screenshot"] == r["captures"][0]["png"]
    args = [c["args"] for c in uloop_calls(tmp) if c["args"][0] in ("control-play-mode", "screenshot")]
    assert args == [["control-play-mode", "--action", "Play"], ["screenshot", "--window-name", "Game", "--capture-mode", "rendering"],
                    ["screenshot", "--window-name", "Scene"], ["control-play-mode", "--action", "Stop"]]
    v = h.run("unity_record", {"repo": "o/game", "branch": "main", "seconds": 999})
    assert v["ok"] and v["video"]["mime"] == "video/mp4" and base64.b64decode(v["video"]["data"])[4:8] == b"ftyp"
    assert v["unity"]["seconds"] == 20.0                                              # clamped
    monkeypatch.setenv("ULOOP_VIDEO_BYTES", str(11 * 1024 * 1024))
    assert "10 MB" in h.run("unity_record", {"repo": "o/game", "branch": "main"})["detail"]
    calls = [c["args"] for c in uloop_calls(tmp)]
    assert calls[-1] == ["control-play-mode", "--action", "Stop"]                    # Play Mode always stopped again


def test_try_with_capture_only_after_a_clean_compile(pc):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat { int speed; }\n")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "good change")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", str(origin), "HEAD:refs/heads/nova-dev/task-7")
    r = h.run("unity_try", {"repo": "o/game", "branch": "main", "ref": "nova-dev/task-7", "sha": sha, "capture": True})
    assert r["ok"] and r["unity"]["views"] == ["game", "scene"] and len(r["captures"]) == 2
    h.run("unity_back", {"repo": "o/game", "branch": "main"})
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat { BROKEN }\n")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "bad change")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", "-f", str(origin), "HEAD:refs/heads/nova-dev/task-7")
    r = h.run("unity_try", {"repo": "o/game", "branch": "main", "ref": "nova-dev/task-7", "sha": sha, "capture": True})
    assert not r["ok"] and "captures" not in r


def editor_link(d):
    """Stands in for the NOVA kit's NovaEditorLink while Play Mode runs: answers inbox commands in outbox."""
    live = d / "Library" / "NovaLive"
    (live / "inbox").mkdir(parents=True, exist_ok=True)
    (live / "outbox").mkdir(parents=True, exist_ok=True)
    (live / "state.json").write_text('{"playing": true}')
    values = {"Boat.speed": 10.0}

    def tick(_seconds=0):
        (live / "state.json").touch()
        for f in sorted((live / "inbox").glob("*.json")):
            m = json.loads(f.read_text())
            if m["cmd"] == "set":
                prev = values.get(m["args"][1])
                values[m["args"][1]] = m["args"][2]
                reply = {"ok": True, "result": {"previous": prev, "value": m["args"][2]}}
            elif m["cmd"] == "tunables":
                reply = {"ok": True, "result": [{"id": "Main:/Boat", "key": "Boat.speed", "type": "float", "value": values["Boat.speed"]}]}
            else:
                reply = {"ok": False, "error": "not handled"}
            f.unlink()
            (live / "outbox" / f.name).write_text(json.dumps(reply))
    return tick, values


def test_a_game_being_played_is_never_interrupted(pc):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    d = h.checkout("o/game")
    tick, values = editor_link(d)
    st = h.status()["projects"]["o/game"]
    assert st["playing"] and st["link"]
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat { int speed; }\n")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "agent change")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", str(origin), "HEAD:refs/heads/nova-dev/task-8")
    before = len(uloop_calls(tmp))
    r = h.run("unity_try", {"repo": "o/game", "branch": "main", "ref": "nova-dev/task-8", "sha": sha, "capture": True})
    assert not r["ok"] and r["playing"] and git(d, "rev-parse", "HEAD") != sha              # nothing checked out
    for a in ("unity_compile", "unity_tests", "unity_scene", "unity_back", "unity_checkout"):
        assert h.run(a, {"repo": "o/game", "branch": "main"})["playing"]
    assert len(uloop_calls(tmp)) == before                                                   # Unity not even asked
    c = h.run("unity_capture", {"repo": "o/game", "branch": "main", "play": True})
    v = h.run("unity_record", {"repo": "o/game", "branch": "main", "seconds": 3})
    assert c["ok"] and v["ok"]
    assert not any(x["args"][0] == "control-play-mode" for x in uloop_calls(tmp)[before:])   # never Play, never Stop
    assert ["screenshot", "--window-name", "Game", "--capture-mode", "rendering"] in [x["args"] for x in uloop_calls(tmp)]


def test_live_values_reach_the_running_game_through_the_editor_link(pc):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    d = h.checkout("o/game")
    p = {"repo": "o/game", "branch": "main"}
    assert "press Play" in h.run("unity_live", {**p, "cmds": [{"cmd": "tunables"}]})["detail"]      # no link: refused
    tick, values = editor_link(d)
    h._sleep = tick
    r = h.run("unity_live", {**p, "cmds": [{"cmd": "tunables"}, {"cmd": "set", "args": ["Main:/Boat", "Boat.speed", 14.0]}]})
    assert r["ok"] and r["live"][0]["result"][0]["key"] == "Boat.speed" and r["live"][1]["result"] == {"previous": 10.0, "value": 14.0}
    assert values["Boat.speed"] == 14.0 and not list((d / "Library" / "NovaLive" / "inbox").glob("*"))
    assert "limited" in h.run("unity_live", {**p, "cmds": [{"cmd": "destroy", "args": ["Main:/Boat"]}]})["detail"]
    h._sleep = lambda s: None                                # the game stops answering: no command is left behind
    (d / "Library" / "NovaLive" / "state.json").touch()
    import time as _t
    t0 = _t.time()
    r = h.run("unity_live", {**p, "cmds": [{"cmd": "hello"}], "timeout": 0.3})
    assert not r["ok"] and "no answer" in r["live"][0]["error"] and _t.time() - t0 < 3
    assert not list((d / "Library" / "NovaLive" / "inbox").glob("*.json"))


def test_status_asks_uloop_rarely_during_fast_polling(pc):
    h, origin, work, tmp = pc
    h.run("unity_checkout", {"repo": "o/game", "branch": "main"})
    n0 = len(uloop_calls(tmp))
    for _ in range(5):
        h.status()
    calls = [c["args"][0] for c in uloop_calls(tmp)[n0:]]
    assert calls.count("-v") <= 1 and calls.count("status") <= 1


FAKE_TASKLIST = r"""#!/usr/bin/env python3
import os, sys, pathlib
alive = pathlib.Path(os.environ["UNITY_ALIVE"])
pid = sys.argv[sys.argv.index("/FI") + 1].split()[-1]
print(f'"{os.environ.get("UNITY_IMAGE", "Unity.exe")}","{pid}","Console","1","2,000,000 K"' if alive.exists() else
      "INFO: No tasks are running which match the specified criteria.")
"""
FAKE_TASKKILL = r"""#!/usr/bin/env python3
import os, sys, pathlib
pathlib.Path(os.environ["TASKKILL_LOG"]).open("a").write(" ".join(sys.argv[1:]) + "\n")
if os.environ.get("UNITY_ASKS_TO_SAVE") != "1":
    pathlib.Path(os.environ["UNITY_ALIVE"]).unlink(missing_ok=True)
"""


def test_start_game_opens_unity_on_the_scene_and_plays_then_close_asks_unity_to_close(pc, monkeypatch):
    h, origin, work, tmp = pc
    for name, body in (("tasklist", FAKE_TASKLIST), ("taskkill", FAKE_TASKKILL)):
        f = tmp / "bin" / name
        f.write_text(body)
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    alive, killed = tmp / "unity-alive", tmp / "taskkill.log"
    monkeypatch.setenv("UNITY_ALIVE", str(alive))
    monkeypatch.setenv("TASKKILL_LOG", str(killed))
    p = {"repo": "o/game", "branch": "main"}
    h.run("unity_checkout", p)
    d = h.checkout("o/game")
    monkeypatch.setenv("ULOOP_STATE", "NotRunning")
    r = h.run("unity_start", {**p, "maximize": True})
    assert r["ok"] and r["unity"]["opened"] and r["unity"]["scene"] == "Assets/Scenes/Island.unity"
    assert "- path: Assets/Scenes/Island.unity" in (d / "Library" / "LastSceneManagerSetup.txt").read_text()
    assert json.loads((d / "Library" / "NovaLive" / "play.json").read_text()) == {"maximize": True}
    args = [c["args"] for c in uloop_calls(tmp)]
    assert args.index(["launch"]) < args.index(["control-play-mode", "--action", "Play"])
    # already playing: nothing is asked of Unity
    (d / "Library" / "NovaLive" / "state.json").write_text("{}")
    n = len(uloop_calls(tmp))
    assert "already running" in h.run("unity_start", p)["detail"] and len(uloop_calls(tmp)) == n
    # close: Stop first, then the graceful close of Unity's own process only (pid from EditorInstance.json, Unity.exe)
    assert "already closed" in h.run("unity_close", p)["detail"] and not killed.exists()
    (d / "Library" / "EditorInstance.json").write_text(json.dumps({"process_id": 4242, "version": "6000.3.10f1"}))
    alive.touch()
    monkeypatch.setenv("UNITY_IMAGE", "notepad.exe")
    assert "already closed" in h.run("unity_close", p)["detail"] and not killed.exists()     # never another program
    monkeypatch.setenv("UNITY_IMAGE", "Unity.exe")
    monkeypatch.setenv("UNITY_ASKS_TO_SAVE", "1")
    r = h.run("unity_close", p)
    assert not r["ok"] and "save" in r["detail"] and killed.read_text().split("\n")[0] == "/PID 4242"   # no /F
    assert ["control-play-mode", "--action", "Stop"] in [c["args"] for c in uloop_calls(tmp)]
    monkeypatch.setenv("UNITY_ASKS_TO_SAVE", "0")
    assert h.run("unity_close", p) == {"ok": True, "detail": "Unity closed"} and not alive.exists()


def test_agent_playtest_runs_the_approved_commit_s_tests_and_returns_metrics_and_captures(pc, monkeypatch):
    h, origin, work, tmp = pc
    p = {"repo": "o/game", "branch": "main"}
    h.run("unity_checkout", p)
    d = h.checkout("o/game")
    (work / "Assets" / "Scripts" / "Boat.cs").write_text("class Boat { float hitstop = 0.08f; }\n")
    git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "agent change")
    sha = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", str(origin), "HEAD:refs/heads/nova-dev/task-9")
    job = {**p, "ref": "nova-dev/task-9", "sha": sha}
    assert "bad test filter" in h.run("unity_playtest", {**job, "filter_type": "regex", "filter": "x; rm -rf /"})["detail"]
    old = d / "Library" / "NovaPlaytest" / "shots"
    old.mkdir(parents=True)
    (old / "stale.png").write_bytes(b"\x89PNG\r\n\x1a\nold")                     # never reported as this run's
    monkeypatch.setenv("ULOOP_PLAYTEST", "ok")
    r = h.run("unity_playtest", {**job, "filter_type": "regex", "filter": "^Impact\\.Tests\\.", "modes": ["EditMode", "PlayMode"]})
    assert r["ok"] and git(d, "rev-parse", "HEAD") == sha and "EditMode 3/3, PlayMode 3/3" in r["detail"]
    assert r["metrics"]["metrics"]["combat.hitstop_ms.p50"] == 80
    assert [s["name"] for s in r["shots"]] == ["arena"]                            # bad names and stale files dropped
    calls = [c["args"] for c in uloop_calls(tmp) if c["args"][0] == "run-tests"]
    assert calls[-1][:3] == ["run-tests", "--test-mode", "PlayMode"] and "--filter-value" in calls[-1]
    assert calls[-1][calls[-1].index("--filter-value") + 1] == "^Impact\\.Tests\\."
    monkeypatch.setenv("ULOOP_PLAYTEST", "fail")
    r = h.run("unity_playtest", {**job, "modes": ["PlayMode"]})
    assert not r["ok"] and r["unity"]["tests"]["PlayMode"]["Failed"][0]["line"] == 42
    (d / "Assets" / "Scripts" / "Boat.cs").write_text("BROKEN")                     # owner's unsaved edit: refused
    assert "unsaved" in h.run("unity_playtest", job)["detail"]
    git(d, "checkout", "--", ".")
    (d / "Library" / "NovaLive").mkdir(parents=True, exist_ok=True)
    (d / "Library" / "NovaLive" / "state.json").write_text("{}")                    # the owner plays: never interrupted
    assert h.run("unity_playtest", job)["playing"]


def test_relay_child_processes_never_open_a_console_window(monkeypatch):
    """Owner report 2026-12-07: a cmd window per uloop/git call made the PC unusable."""
    monkeypatch.setattr(host_mod.os, "name", "posix")
    assert host_mod.hidden_window() == {}
    seen = {}

    def run(argv, **kw):
        seen.update(kw)
        return type("P", (), {"returncode": 0, "stdout": "1.0", "stderr": ""})()
    monkeypatch.setattr(host_mod, "hidden_window", lambda: {"creationflags": 0x08000000})
    host_mod.UnityHost({"unity_host": {}}, run=run)._cmd(["uloop", "-v"], None, 5)
    assert seen["creationflags"] == 0x08000000
