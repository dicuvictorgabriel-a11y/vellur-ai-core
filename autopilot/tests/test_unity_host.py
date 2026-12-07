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
if a == ["status"]: print(json.dumps({"State": "Ready"})); sys.exit(0)
if a[0] == "compile":
    bad = pathlib.Path("Assets/Scripts/Boat.cs").read_text().count("BROKEN")
    if bad:
        print(json.dumps({"Success": False, "Errors": [{"File": "Assets/Scripts/Boat.cs", "Line": 3, "Message": "CS1002: ; expected"}], "Warnings": []}))
        sys.exit(1)
    print(json.dumps({"Success": True, "Errors": [], "Warnings": [{"File": "Assets/A.cs", "Line": 1, "Message": "unused"}]})); sys.exit(0)
if a[0] == "screenshot":
    p = pathlib.Path(".uloop/outputs/shot.png"); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\x89PNG\r\n\x1a\nfake"); print(json.dumps({"ScreenshotPaths": [str(p)]})); sys.exit(0)
if a[0] in ("launch", "control-play-mode", "get-logs", "run-tests"): print(json.dumps({"ok": True})); sys.exit(0)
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
    cfg = {"unity_host": {"enabled": True, "root": str(root), "projects": []}}
    return host_mod.UnityHost(cfg), origin, work, tmp_path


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
    (d / "Library").mkdir()
    assert h.run("unity_open", {"repo": "o/game", "branch": "main"})["unity"]["cache"] == "warm"     # Library kept
    c = h.run("unity_compile", {"repo": "o/game", "branch": "main"})
    assert c["ok"] and c["unity"]["messages"] == [{"severity": "warning", "file": "Assets/A.cs", "line": 1, "message": "unused"}]
    assert h.run("unity_play", {"repo": "o/game", "branch": "main"})["ok"]
    s = h.run("unity_screenshot", {"repo": "o/game", "branch": "main"})
    assert s["ok"] and s["screenshot"]
    st = h.status()
    assert st["uloop"] == "3.38.1" and st["projects"]["o/game"] == {"present": True, "library": True, "editor": "Ready"}
    calls = uloop_calls(tmp)
    assert all(c["selfupdate_off"] == "1" for c in calls)
    assert not any("execute-dynamic-code" in c["args"] for c in calls)
    assert {tuple(c["args"][:1]) for c in calls} <= {("-v",), ("status",), ("launch",), ("compile",), ("control-play-mode",), ("screenshot",)}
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
    (d / "Assets" / "Scenes").mkdir()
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
