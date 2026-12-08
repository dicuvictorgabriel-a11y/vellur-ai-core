"""NOVA's Unity route (docs/UNITY.md): nova-unity (project tool, static checks, generated workflow), nova-xbox's unity6
engine, the controller's GitHub Actions driver (app/unity.py) against a mocked GitHub, the write-only licence, the
quality gate and the registry. Unity itself never runs here and nothing reaches GitHub: the CI run is simulated."""
import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx
import pytest

import test_agent
from app import engines as reg
from app import quality as qa
from app.unity import SECRETS, UnityCI, licence_looks_valid
from test_agent import ADMIN, WRITE, agents  # noqa: F401  (agents is a fixture)

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-unity"
XBOX = ROOT / "agent" / "nova-xbox"
REQUIRED = os.environ.get("NOVA_UNITY_REQUIRED") == "1"     # CI installs tree-sitter-c-sharp and actionlint
LICENCE = "<root><License id=\"Terms\"><DeveloperData Value=\"AAAA\"/><Features/></License></root>"


def env():
    e = dict(os.environ)
    e.setdefault("NOVA_UNITY_PYTHON", sys.executable)
    return e


def cli(*args):
    p = subprocess.run([sys.executable, str(TOOL), "--json", *args], capture_output=True, text=True, env=env(), timeout=300)
    return p.returncode, json.loads(p.stdout[p.stdout.index("{"):])


def has_parser() -> bool:
    py = env()["NOVA_UNITY_PYTHON"]
    return subprocess.run([py, "-c", "import tree_sitter, tree_sitter_c_sharp"], capture_output=True).returncode == 0


def game(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    code, out = cli("init", str(repo / "game"), "--name", "Kinetic")
    assert code == 0 and out["ok"], out
    return repo / "game"


def problems(out) -> str:
    return "\n".join(f"{p}" for p in out.get("problems") or [])


# ── nova-unity: init, check, negative cases ────────────────────────────────────────────────────────────────────────
def test_third_person_template_writes_an_animated_humanoid_game_from_cc0_packs(tmp_path):
    """Owner decision 2026-12-07: new Unity games start from a working third-person game (animated Humanoid,
    Cinemachine camera, Xbox controls, CC0 props), never from nothing. The packs are faked offline: the template's
    members inside zips whose hashes a copy of the index pins, already in the nova-assets cache."""
    import hashlib, zipfile
    tpl = json.loads((ROOT / "agent" / "unity" / "templates" / "third-person" / "template.json").read_text())
    index = json.loads((ROOT / "agent" / "xbox" / "assets" / "index.json").read_text())
    packs = {p["id"]: p for p in index["packs"]}
    cache = tmp_path / "cache"
    for asset in tpl["assets"]:
        p = packs[asset["id"]]                      # every template pack is a pinned CC0 pack of the index
        assert p["licence"] == "CC0-1.0"
        name = p["url"].rsplit("/", 1)[1].replace("%20", " ").replace("%28", "(").replace("%29", ")")
        (cache / p["id"]).mkdir(parents=True)
        z = cache / p["id"] / name
        with zipfile.ZipFile(z, "w") as zf:
            for m in asset["members"]:
                zf.writestr(p["root"] + m, b"Kaydara FBX Binary  \x00fake")
            if p.get("licence_file"):
                zf.writestr(p["licence_file"], "CC0")
        p["sha256"] = hashlib.sha256(z.read_bytes()).hexdigest()
    (tmp_path / "index.json").write_text(json.dumps(index))
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    e = env() | {"NOVA_ASSETS_INDEX": str(tmp_path / "index.json"), "NOVA_ASSETS_CACHE": str(cache)}
    r = subprocess.run([sys.executable, str(TOOL), "--json", "init", str(repo / "game"), "--name", "Meadow",
                        "--template", "third-person"], capture_output=True, text=True, env=e, timeout=300)
    out = json.loads(r.stdout[r.stdout.index("{"):])
    assert r.returncode == 0 and out["ok"] and out["template"] == "third-person", out
    g = repo / "game"
    for f in ("Assets/Game/ThirdPersonPlayer.cs", "Assets/Game/HumanoidAnimator.cs", "Assets/Game/PlayerCamera.cs",
              "Assets/Tests/PlayMode/ThirdPersonTests.cs", "Assets/Nova/Editor/NovaHumanoidImport.cs",
              "Assets/Resources/Models/Characters/Humanoid/AnimationLibrary_Unity_Standard.fbx",
              "Assets/Resources/Models/Props/tree_oak.fbx", "assets.lock.json", "CREDITS.md"):
        assert (g / f).is_file(), f
    for f in tpl["remove"]:
        assert not (g / f).exists(), f
    assert "PlayerBall" not in "".join(x.read_text() for x in (g / "Assets").rglob("*.cs"))
    deps = json.loads((g / "Packages" / "manifest.json").read_text())["dependencies"]
    assert deps["com.unity.cinemachine"] == json.loads((ROOT / "agent/unity/unity.json").read_text())["packages"]["catalog"]["com.unity.cinemachine"]["version"]
    assert "Unity.Cinemachine" in (g / "Assets/Game/Game.asmdef").read_text()
    ledger = json.loads((g / "assets.lock.json").read_text())
    assert "Assets/Resources/Models/Characters/Humanoid/AnimationLibrary_Unity_Standard.fbx" in json.dumps(ledger)
    code, chk = cli("check", str(g))
    assert code == 0 and chk["ok"], problems(chk)
    # The runner's presentation facts accept the template as it is: ≥ 3 models, a character, the ledger.
    import importlib.util
    spec = importlib.util.spec_from_file_location("runner_mod", ROOT / "agent" / "runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    look = runner.look_facts(g)
    assert look["models"] >= 3 and look["character_models"] >= 1 and look["ledger"], look
    # Without nova-assets' packs (no network) the template still writes the code and says how to finish.
    e2 = env() | {"NOVA_ASSETS_INDEX": str(tmp_path / "index.json"), "NOVA_ASSETS_CACHE": str(tmp_path / "empty"),
                  "HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
    r = subprocess.run([sys.executable, str(TOOL), "--json", "init", str(repo / "other"), "--name", "Other",
                        "--template", "third-person"], capture_output=True, text=True, env=e2, timeout=300)
    out = json.loads(r.stdout[r.stdout.index("{"):])
    assert r.returncode == 1 and not out["ok"] and out["problems"] and (repo / "other/Assets/Game/ThirdPersonPlayer.cs").is_file()


def test_humanoid_import_is_part_of_the_kit_and_matches_the_template_folder():
    src = (ROOT / "agent/unity/kit/Assets/Nova/Editor/NovaHumanoidImport.cs").read_text()
    assert "ModelImporterAnimationType.Human" in src and "bakeAxisConversion = true" in src and '"/Humanoid/"' in src
    assert "Assets/Nova/Editor/NovaHumanoidImport.cs" in TOOL.read_text()
    tpl = json.loads((ROOT / "agent/unity/templates/third-person/template.json").read_text())
    assert any(a["to"].endswith("/Humanoid") for a in tpl["assets"])
    boot = (ROOT / "agent/unity/templates/third-person/Assets/Game/GameBoot.cs").read_text()
    assert 'Models/Characters/Humanoid/AnimationLibrary_Unity_Standard' in boot


def test_init_creates_a_project_that_passes_the_check(tmp_path):
    g = game(tmp_path)
    pins = json.loads((ROOT / "agent" / "unity" / "unity.json").read_text())
    assert (g / "ProjectSettings" / "ProjectVersion.txt").read_text().startswith(f"m_EditorVersion: {pins['editor']['version']}")
    for f in ("Assets/Nova/Editor/NovaBuild.cs", "Assets/Nova/Runtime/NovaLive.cs", "Assets/WebGLTemplates/Nova/nova-live.js",
              "Assets/Game/GameBoot.cs", "Assets/Tests/PlayMode/PlayerBallTests.cs", "nova-xbox.json"):
        assert (g / f).is_file(), f
    assert (g.parent / ".github" / "workflows" / "nova-unity.yml").is_file()      # workflows live at the repository root
    assert "/game/[Ll]ibrary/" in (g.parent / ".gitignore").read_text()
    cfg = json.loads((g / "nova-xbox.json").read_text())
    assert cfg["engine"] == "unity6" and cfg["identity"] == "Nova.Kinetic"
    code, out = cli("check", str(g))
    assert code == 0 and out["ok"], problems(out)
    assert out["tests"]["editmode"] >= 1 and out["tests"]["playmode"] >= 1 and out["scripts"] >= 6
    if REQUIRED:
        assert has_parser()
    if has_parser():
        assert out["syntax"] != "unavailable"
    code, again = cli("init", str(g), "--name", "Kinetic")
    assert code == 2 and "adopt" in again["error"]


def test_check_reports_the_mistakes_models_make_in_unity_6(tmp_path):
    g = game(tmp_path)
    (g / "Assets" / "Game" / "Broken.cs").write_text(
        "using UnityEngine;\nusing UnityEditor;\nusing Unity.Cinemachine;\n"
        "public class Broken : MonoBehaviour {\n"
        "  void Start() { Application.LoadLevel(1); var r = GetComponent<Rigidbody>(); r.sleepVelocity = 1; }\n"
        "}\n")
    (g / "Assets" / "Game" / "Godotish.cs").write_text("extends Node\nfunc _ready():\n\tpass\n")
    (g / "Assets" / "Game" / "Dup.cs").write_text("using UnityEngine;\nnamespace Game { public class PlayerBall : MonoBehaviour {} }\n")
    (g / "Assets" / "Game" / "Shadow.cs").write_text(  # task 55: a member named Screen broke Screen.width (CS1061)
        "using UnityEngine;\npublic class Shadow : MonoBehaviour {\n  public int Screen { get; private set; }\n"
        "  void OnGUI() { GUI.Label(new Rect(0, 0, UnityEngine.Screen.width, 20), \"x\"); }\n}\n")
    code, out = cli("check", str(g))
    text = problems(out)
    assert code == 1 and not out["ok"]
    assert "UnityEditor" in text                               # editor API in a player script
    assert "Unity.Cinemachine" in text or "cinemachine" in text  # namespace without package / asmdef reference
    assert "LoadLevel" in text and "sleepVelocity" in text
    assert "Godotish.cs" in text                                # GDScript is not C#
    assert "PlayerBall" in text and "also defined" in text      # duplicate type in one assembly
    assert "Shadow.cs" in text and "CurrentScreen" in text      # a member hiding UnityEngine.Screen


def test_check_reports_members_declared_twice(tmp_path):
    """Task 56 failed to compile on two `Props` members in one class (CS0102); overloads and #if branches stay legal."""
    if not has_parser():
        assert not REQUIRED
        pytest.skip("tree-sitter-c-sharp is not installed here")
    g = game(tmp_path)
    (g / "Assets" / "Game" / "World.cs").write_text(
        "using UnityEngine;\nnamespace Game { public class World : MonoBehaviour {\n"
        "  public const string Props = \"Models/Props/\";\n  static Transform Props;\n"
        "  void Spawn() {}\n  void Spawn(int n) {}\n  class Inner { int Props; }\n} }\n")
    (g / "Assets" / "Game" / "Branches.cs").write_text(
        "namespace Game { public class Branches {\n#if UNITY_EDITOR\n  int x;\n#else\n  int x;\n#endif\n} }\n")
    code, out = cli("check", str(g))
    text = problems(out)
    assert code == 1 and "World.cs:4" in text and "'Props' is declared twice" in text and "CS0102" in text
    assert "Spawn" not in text and "Branches.cs" not in text


def test_check_enforces_pins_packages_and_the_kit(tmp_path):
    g = game(tmp_path)
    pv = g / "ProjectSettings" / "ProjectVersion.txt"
    pv.write_text("m_EditorVersion: 2020.1.9f1\n")
    mf = g / "Packages" / "manifest.json"
    m = json.loads(mf.read_text())
    m["dependencies"]["com.unity.textmeshpro"] = "3.0.6"
    m["dependencies"]["com.unity.test-framework"] = "1.1.0"
    m["dependencies"]["com.example.thing"] = "file:../../outside"
    mf.write_text(json.dumps(m))
    kit = g / "Assets" / "Nova" / "Editor" / "NovaBuild.cs"
    kit.write_text(kit.read_text() + "\n// changed\n")
    code, out = cli("check", str(g))
    text = problems(out)
    assert code == 1
    for needle in ("2020.1.9f1", "textmeshpro", "test-framework", "file:", "NovaBuild.cs"):
        assert needle in text, needle
    # adopt restores the kit and reports (never changes) the editor version
    code, out = cli("adopt", str(g))
    assert code == 0 and out["upgrade_needed"] and "2020.1.9f1" in out["note"]
    assert pv.read_text() == "m_EditorVersion: 2020.1.9f1\n"
    assert "// changed" not in kit.read_text()


def test_packages_catalog_and_add(tmp_path):
    g = game(tmp_path)
    code, out = cli("packages")
    names = {p["name"] for p in out["packages"]}
    assert {"com.unity.inputsystem", "com.unity.cinemachine", "com.unity.ai.navigation"} <= names
    code, out = cli("packages", "add", str(g), "com.unity.cinemachine")
    assert code == 0 and "Unity.Cinemachine" in out["note"]
    assert json.loads((g / "Packages" / "manifest.json").read_text())["dependencies"]["com.unity.cinemachine"] == out["version"]
    code, out = cli("packages", "add", str(g), "com.example.unknown")
    assert code == 2 and "catalog" in out


def test_pack_web_flattens_only_a_nova_template_build(tmp_path):
    src = tmp_path / "webgl"
    (src / "Build").mkdir(parents=True)
    (src / "index.html").write_text("<html></html>")
    for n in ("Game.loader.js", "Game.framework.js", "Game.wasm", "Game.data"):
        (src / "Build" / n).write_bytes(b"x")
    code, out = cli("pack-web", str(src), str(tmp_path / "out"))
    assert code == 1 and "nova-live.js" in out["error"]
    (src / "nova-live.js").write_text("//")
    code, out = cli("pack-web", str(src), str(tmp_path / "out"))
    assert code == 0 and out["files"] == 6
    assert sorted(os.listdir(tmp_path / "out")) == sorted(["index.html", "nova-live.js", "Game.loader.js", "Game.framework.js",
                                                           "Game.wasm", "Game.data"])
    (src / "Build" / "Game.wasm.br").write_bytes(b"x")         # compressed builds cannot be served by Live Game
    code, out = cli("pack-web", str(src), str(tmp_path / "out"))
    assert code == 1 and "compression" in out["error"]


# ── the generated workflow ─────────────────────────────────────────────────────────────────────────────────────────
def test_workflow_is_generated_pinned_and_lints(tmp_path):
    g = game(tmp_path)
    wf = (g.parent / ".github" / "workflows" / "nova-unity.yml").read_text()
    p = subprocess.run([sys.executable, str(TOOL), "workflow", str(g)], capture_output=True, text=True, env=env())
    assert p.returncode == 0 and p.stdout == wf
    uses = re.findall(r"uses:\s*(\S+)", wf)
    assert uses and all(re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", u) for u in uses), uses
    pins = json.loads((ROOT / "agent" / "unity" / "unity.json").read_text())
    assert pins["editor"]["version"] in wf and "nova-ci/**" in wf and "projectPath: game" in wf
    for secret in SECRETS:
        assert f"secrets.{secret}" in wf
    assert "Nova.EditorTools.NovaBuild.BuildWeb" in wf and "Nova.EditorTools.NovaBuild.BuildUWP" in wf
    assert "AppxPackageSigningEnabled=false" in wf and "SideloadOnly" in wf
    # owner report 2026-12-06: the cache keys came out as `${ hashFiles(...) }`, which GitHub leaves unevaluated
    assert wf.count("-${{ hashFiles('game/Packages/manifest.json'") == 3, re.findall(r"key: .*", wf)
    assert not re.search(r"\$\{ ", wf), "a GitHub expression with single braces"
    # owner report 2026-12-06: game-ci turns containerRegistryImageVersion into a Number, so "3.2.2" pulled
    # `…-linux-il2cpp-NaN`; the exact pinned images go in customImage instead
    images = pins["images"]
    assert "containerRegistryImageVersion" not in wf
    # owner report 2026-12-07: the image pull hit "No space left on device" on ubuntu-24.04; both Linux jobs free disk
    # first with a plain shell step (no third-party action)
    assert wf.count("name: Free disk space for the Unity image") == 2 and "/usr/local/lib/android" in wf
    assert re.findall(r"customImage: (\S+)", wf) == [images["test"], images["webgl"], images["uwp"]]
    assert all(images[k].startswith("unityci/editor:") and images[k].endswith("-" + images["registry_version"])
               and pins["editor"]["version"] in images[k] for k in ("test", "webgl", "uwp"))
    lint = shutil.which("actionlint") or str(Path(env()["NOVA_UNITY_PYTHON"]).parent / "actionlint")
    if not os.path.isfile(lint):
        if REQUIRED:
            pytest.fail("actionlint is required in CI")
        pytest.skip("actionlint not installed")
    r = subprocess.run([lint, "-shellcheck=", "-pyflakes=", str(g.parent / ".github" / "workflows" / "nova-unity.yml")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_kit_sources_and_live_flag():
    kit = ROOT / "agent" / "unity" / "kit" / "Assets"
    build = (kit / "Nova" / "Editor" / "NovaBuild.cs").read_text()
    assert "EditorApplication.Exit" in build and "IPostprocessBuildWithReport" in build
    tpl = (kit / "WebGLTemplates" / "Nova" / "index.html").read_text()
    assert 'data-engine="unity"' in tpl and "createUnityInstance" in tpl
    js = (ROOT / "agent" / "xbox" / "engines" / "godot3" / "live" / "nova-live.js").read_text()
    assert "data-engine" in js and "godot3" in js
    asm = json.loads((kit / "Nova" / "Editor" / "Nova.Editor.asmdef").read_text())
    assert asm["includePlatforms"] == ["Editor"]



def test_every_kit_file_is_installed_and_the_playtest_tools_are_safe():
    """Every file of agent/unity/kit is in nova-unity's KIT_FILES (2026-12-07: NovaEditorLink.cs was not, so projects
    never got the live link), and the playtest pieces stay inert in a normal game."""
    import ast
    kit = ROOT / "agent" / "unity" / "kit"
    tree = ast.parse(TOOL.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "KIT_FILES")
    listed = set(ast.literal_eval(node.value))
    present = {str(f.relative_to(kit)) for f in kit.rglob("*") if f.is_file() and f.suffix != ".meta"}
    assert present - listed == set(), "kit files nova-unity would never install"
    bots = json.loads((kit / "Assets" / "Nova" / "Bots" / "Nova.Bots.asmdef").read_text())
    assert bots["defineConstraints"] == ["NOVA_INPUT_SYSTEM"]                  # no Input System → not compiled at all
    assert bots["versionDefines"][0]["name"] == "com.unity.inputsystem"
    metrics = (kit / "Assets" / "Nova" / "Runtime" / "NovaMetrics.cs").read_text()
    assert "SubsystemRegistration" in metrics and "HideAndDontSave" not in metrics   # reset per Play session, no leak
    bot = (kit / "Assets" / "Nova" / "Bots" / "NovaBot.cs").read_text()
    assert "EnableDevice" in bot and "Application.quitting += Remove" in bot          # the owner's pad comes back
    # batch-mode CI has no focus: without IgnoreFocus the game never saw the bot (task 53); restored on Remove
    assert "BackgroundBehavior.IgnoreFocus" in bot and "RestoreFocus();" in bot.split("public static void Remove()")[1]
    # batch-mode CI still drops the bot's input (runs 47887071863-47899273578): NovaBot tests there are ignored, and the
    # template proves the same movement through Drive()
    tpl = (ROOT / "agent/unity/templates/third-person/Assets/Tests/PlayMode/ThirdPersonTests.cs").read_text()
    assert "if (Application.isBatchMode) Assert.Ignore(" in tpl and "player.Drive(" in tpl
    pt = (kit / "Assets" / "Nova" / "Runtime" / "NovaPlaytest.cs").read_text()
    # batch-mode CI never resumes WaitForEndOfFrame: a capture there hung each test until Unity's timeout (task 53)
    assert "Application.isBatchMode" in pt and pt.index("if (!CanCapture)") < pt.index("new WaitForEndOfFrame()")


# ── nova-xbox knows the unity6 engine ──────────────────────────────────────────────────────────────────────────────
def xbox(*args):
    e = env()
    e["NOVA_UNITY"] = str(TOOL)
    p = subprocess.run([sys.executable, str(XBOX), "--json", *args], capture_output=True, text=True, env=e, timeout=300)
    return p.returncode, json.loads(p.stdout[p.stdout.index("{"):])


def test_nova_xbox_routes_unity_games_to_ci(tmp_path):
    g = game(tmp_path)
    code, out = xbox("test", str(g))
    assert out["ok"] is None and out["engine"] == "unity6" and "GitHub Actions" in out["detail"]
    code, out = xbox("build", str(g))
    assert out["ok"] is None and out["stage"] == "ci" and out["engine_id"] == "unity6"
    code, out = xbox("engines")
    assert "unity6" in json.dumps(out)
    (g / "Assets").rename(g / "NotAssets")
    code, out = xbox("test", str(g))
    assert not out.get("ok") and "Assets" in json.dumps(out)


# ── the runner: a CI browser build is unpacked with the same rules ─────────────────────────────────────────────────
def test_runner_accepts_only_flat_ci_browser_builds(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("agent_runner_unity", ROOT / "agent" / "runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    monkeypatch.setattr(runner, "save_state", lambda t: None)
    monkeypatch.setattr(runner, "web_runtime", lambda t, proj, wdir, out: {"ran": True, "ok": True})

    def zipped(files):
        p = tmp_path / f"w{len(os.listdir(tmp_path))}.zip"
        with zipfile.ZipFile(p, "w") as z:
            for n, b in files.items():
                z.writestr(n, b)
        return str(p)
    t = {}
    good = zipped({"index.html": "<html>", "nova-live.js": "//", "G.loader.js": "1", "G.wasm": "1", "G.data": "1"})
    r = runner.ci_web(t, good, str(tmp_path / "web"), str(tmp_path))
    assert r["ok"] and r["files"] == 5 and t["xbox_web"] == os.path.realpath(good) and r["runtime"]["ok"]
    # Unity StreamingAssets (Addressables) is the one subfolder allowed
    t = {}
    sa = zipped({"index.html": "<html>", "G.wasm": "1", "StreamingAssets/aa/catalog.bin": "c",
                 "StreamingAssets/aa/WebGL/g_all_1a.bundle": "b"})
    r = runner.ci_web(t, sa, str(tmp_path / "web3"), str(tmp_path))
    assert r["ok"] and r["files"] == 4 and (tmp_path / "web3" / "StreamingAssets" / "aa" / "WebGL" / "g_all_1a.bundle").is_file()
    for bad in ({"index.html": "x", "Build/G.wasm": "1"}, {"index.html": "x", "evil.sh": "1"}, {"G.wasm": "1"},
                {"index.html": "x", "StreamingAssets/../x.json": "1"}, {"index.html": "x", "StreamingAssets/a/run.sh": "1"}):
        t = {}
        r = runner.ci_web(t, zipped(bad), str(tmp_path / "web2"), str(tmp_path))
        assert not r["ok"] and "xbox_web" not in t


# ── the controller drives GitHub Actions (mocked GitHub, mocked workspace) ─────────────────────────────────────────
def zip_bytes(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue()


NUNIT = ('<test-run id="2" testcasecount="{t}" result="{r}" total="{t}" passed="{p}" failed="{f}">'
         '<test-suite><test-case fullname="Game.Tests.PlayerBallTests.BallRolls" result="{cr}">'
         '<failure><message>Expected 1 but was 0</message></failure></test-case></test-suite></test-run>')


class CI:
    """GitHub Actions as NOVA sees it through the REST API."""

    def __init__(self, mode="web", jobs=None, tests_failed=0, secrets_present=(), log="", rerun_fixes=None):
        from nacl import public
        self.key = public.PrivateKey.generate()
        self.mode, self.secrets_present, self.log, self.put = mode, set(secrets_present), log, {}
        self.rerun_fixes, self.reruns = rerun_fixes, 0
        self.jobs = jobs or {"licence": "success", "test": "success", "web": "success",
                             "uwp": "success" if mode == "xbox" else "skipped"}
        p, f = 3 - tests_failed, tests_failed
        self.tests = zip_bytes({"editmode-results.xml": NUNIT.format(t=1, p=1, f=0, r="Passed", cr="Passed"),
                                "playmode-results.xml": NUNIT.format(t=2, p=p - 1, f=f, r="Failed" if f else "Passed",
                                                                     cr="Failed" if f else "Passed")})
        self.web = zip_bytes({"index.html": "<html>", "nova-live.js": "//", "Kinetic.loader.js": "1", "Kinetic.wasm": "1",
                              "Kinetic.data": "1", "nova-build.json": "{}"})
        self.uwp = zip_bytes({"Kinetic_1.0.12.0_x64.appx": b"APPX" * 100,
                              "nova-build.json": json.dumps({"unity": "6000.3.10f1", "name": "Kinetic",
                                                             "identity": "Nova.Kinetic", "version": "1.0.12.0"}),
                              "dependencies/Microsoft.VCLibs.x64.14.00.appx": b"V"})

    def handle(self, req: httpx.Request):
        p = req.url.path
        if not p.startswith("/repos/o/r/actions/"):
            return None
        a = p[len("/repos/o/r/actions/"):]
        if a == "secrets/public-key":
            from nacl import encoding
            return httpx.Response(200, json={"key_id": "k1", "key": self.key.public_key.encode(encoding.Base64Encoder()).decode()})
        if a.startswith("secrets/") and req.method == "PUT":
            self.put[a.split("/")[1]] = json.loads(req.content)
            return httpx.Response(201)
        if a == "secrets":
            return httpx.Response(200, json={"secrets": [{"name": n} for n in sorted(self.secrets_present)]})
        run = {"id": 77, "name": "nova-unity", "status": "completed",
               "conclusion": "success" if all(v != "failure" for v in self.jobs.values()) else "failure",
               "path": ".github/workflows/nova-unity.yml@nova-ci/x", "html_url": "https://github.com/o/r/actions/runs/77"}
        if a == "runs":
            return httpx.Response(200, json={"workflow_runs": [run]})
        if a == "runs/77":
            return httpx.Response(200, json=run)
        if a == "runs/77/rerun-failed-jobs" and req.method == "POST":
            self.reruns += 1
            if self.rerun_fixes:
                self.jobs = {n: ("success" if c == "failure" else c) for n, c in self.jobs.items()}
                self.log = ""
            return httpx.Response(201)
        if a == "runs/77/jobs":
            return httpx.Response(200, json={"jobs": [{"id": i, "name": n, "conclusion": c,
                                                       "steps": [{"name": "Unity tests", "conclusion": c}]}
                                                      for i, (n, c) in enumerate(self.jobs.items(), 1)]})
        if a.startswith("jobs/") and a.endswith("/logs"):
            return httpx.Response(200, text=self.log)
        if a == "runs/77/artifacts":
            arts = []
            if self.jobs.get("test") == "success" or self.jobs.get("test") == "failure":
                arts.append(("nova-tests", 1, self.tests))
            if self.jobs.get("web") == "success":
                arts.append(("nova-web", 2, self.web))
            if self.jobs.get("uwp") == "success":
                arts.append(("nova-uwp", 3, self.uwp))
            return httpx.Response(200, json={"artifacts": [
                {"name": n, "id": i, "size_in_bytes": len(b), "expired": False,
                 "archive_download_url": f"https://api.github.com/repos/o/r/actions/artifacts/{i}/zip"} for n, i, b in arts]})
        m = re.fullmatch(r"artifacts/(\d)/zip", a)
        if m:
            return httpx.Response(200, content={"1": self.tests, "2": self.web, "3": self.uwp}[m.group(1)])
        return httpx.Response(404)


@pytest.fixture
def unity_rig(agents, monkeypatch):
    """An AgentManager whose GitHub also answers the Actions API and whose workspace accepts CI builds."""
    uploads: dict = {}
    lazy: dict = {"files": None, "blobs": {}, "fetched": [], "queries": []}
    real_runner = test_agent.FakeRunner.handler

    def runner_handler(self, req):
        p = req.url.path
        if p.endswith("/files") and lazy["files"] is not None:
            lazy["queries"].append(req.url.params.get("lazy"))
            return httpx.Response(200, json={"files": lazy["files"]})
        if p.endswith("/blob"):
            lazy["fetched"].append(req.url.params.get("path"))
            return httpx.Response(200, content=lazy["blobs"][req.url.params.get("path")])
        if req.method == "PUT" and p.endswith(("/xbox-web", "/xbox-package")):
            body = req.content
            uploads[p.rsplit("/", 1)[1]] = body
            if p.endswith("/xbox-web"):
                return httpx.Response(200, json={"ok": True, "ran": True, "files": 6, "bytes": len(body),
                                                 "runtime": {"ran": True, "ok": True, "verdict": "healthy", "seconds": 60,
                                                             "errors": {"total": 0}, "phases": [{"name": "gameplay"}]}})
            return httpx.Response(200, json={"ok": True, "bytes": len(body)})
        return real_runner(self, req)
    monkeypatch.setattr(test_agent.FakeRunner, "handler", runner_handler)
    monkeypatch.setattr(UnityCI, "POLL_S", 0.0)

    def build(ci: CI):
        real_gh = test_agent.FakeGitHub.handler
        monkeypatch.setattr(test_agent.FakeGitHub, "handler", lambda self, req: ci.handle(req) or real_gh(self, req))
        ctrl, router, mgr, runner, gh, admin = agents()
        mgr.set_github_token("github_pat_" + "a" * 30)
        task = {"id": 5, "repo": "o/r", "base": "main", "state": "done"}
        monkeypatch.setattr(mgr, "task", lambda tid: dict(task) if tid == 5 else None)
        return ctrl, mgr, gh, admin
    build.uploads = uploads
    build.lazy = lazy
    return build


def static_ok():
    return {"ran": True, "engine": "unity6", "route": "ci", "unity_version": "6000.3.10f1", "name": "Kinetic", "identity": "Nova.Kinetic",
            "unity_check": {"ran": True, "ok": True, "scripts": 9, "syntax": "tree-sitter-c-sharp", "problems": []}}


def statuses(xf):
    return {c["id"]: c["status"] for c in qa._xbox_checks(xf)}


@pytest.mark.asyncio
async def test_without_a_licence_nothing_is_built_and_the_gate_says_unavailable(unity_rig):
    ctrl, mgr, gh, admin = unity_rig(CI())
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["ci"]["ran"] is False and xf["ci"]["licence"] == "missing"
    assert "Settings → Xbox console" in xf["ci"]["reason"]
    assert not [c for c in gh.calls if c[1].endswith("/git/commits")]           # nothing was pushed, no minutes used
    st = statuses(xf)
    assert st["unity_check"] == "passed" and st["unity_ci"] == "unavailable" and "unity_web_build" not in st
    assert xf["build"]["ok"] is None


@pytest.mark.asyncio
async def test_a_failed_static_check_spends_no_ci_minutes(unity_rig):
    ctrl, mgr, gh, admin = unity_rig(CI(secrets_present=SECRETS))
    bad = static_ok()
    bad["unity_check"] = {"ran": True, "ok": False, "problems": ["Assets/Game/A.cs: UnityEditor in a player script"]}
    xf = await mgr.unity.facts(5, bad, "web")
    assert xf["ci"]["ran"] is False and not [c for c in gh.calls if "/actions/" in c[1]]
    assert statuses(xf)["unity_check"] == "failed"
    ctrl.settings.update({"agent_unity_ci": False})
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["ci"]["ran"] is False and "switched off" in xf["ci"]["reason"]


@pytest.mark.asyncio
async def test_verification_run_collects_tests_and_the_browser_build(unity_rig):
    ci = CI(secrets_present=SECRETS)
    ctrl, mgr, gh, admin = unity_rig(ci)
    xf = await mgr.unity.facts(5, static_ok(), "web")
    c = xf["ci"]
    assert c["ran"] and c["branch"] == "nova-ci/web/task-5" and c["commit"] == "commit1" and c["run_id"] == 77
    assert not ci.put                                                             # secrets already there: none written
    assert xf["tests"]["ok"] and xf["tests"]["passed"] == 3 and xf["tests"]["modes"] == ["editmode", "playmode"]
    assert xf["web"]["ok"] and xf["web"]["source"]["commit"] == "commit1"
    assert zipfile.ZipFile(io.BytesIO(unity_rig.uploads["xbox-web"])).namelist()[0] == "index.html"
    assert xf["build"]["ok"] is None and xf["build"]["stage"] == "ci_web"
    st = statuses(xf)
    assert st["xbox_tests"] == st["unity_web_build"] == st["web_runtime_health"] == "passed"
    assert "xbox_build" not in st                                                 # a browser build is not a package
    files = [c for c in gh.calls if c[1].endswith("/git/blobs")]
    assert files                                                                  # the task's files were pushed


@pytest.mark.asyncio
async def test_compiler_errors_and_failing_tests_go_back_to_the_agent(unity_rig):
    log = ("2026-12-06T10:00:00.1234567Z Assets/Game/PlayerBall.cs(12,9): error CS0246: The type or namespace name "
           "'Rigidbod' could not be found\n2026-12-06T10:00:01Z Scripts have compiler errors.\nnoise line\n")
    ctrl, mgr, gh, admin = unity_rig(CI(secrets_present=SECRETS, log=log,
                                        jobs={"licence": "success", "test": "failure", "web": "skipped", "uwp": "skipped"}))
    xf = await mgr.unity.facts(5, static_ok(), "web")
    errs = xf["ci"]["errors"]
    assert any("error CS0246" in e and "PlayerBall.cs(12,9)" in e for e in errs) and not any("noise" in e for e in errs)
    assert all(not e.startswith("2026-") for e in errs)
    st = statuses(xf)
    assert st["unity_web_build"] == "failed"
    ctrl, mgr, gh, admin = unity_rig(CI(secrets_present=SECRETS, tests_failed=1,
                                        jobs={"licence": "success", "test": "failure", "web": "skipped", "uwp": "skipped"}))
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["tests"]["failed"] == 1 and "Expected 1 but was 0" in xf["tests"]["failures"][0]
    assert statuses(xf)["xbox_tests"] == "failed"
    # infrastructure failures name their cause (owner report 2026-12-07)
    log = ("2026-12-06T21:50:47Z docker: Error response from daemon: manifest for unityci/editor:x-NaN not found\n"
           "2026-12-06T21:50:47Z ##[error]The process '/usr/bin/docker' failed with exit code 125\n"
           "2026-12-06T21:50:48Z [Licensing::Module] Error: Access token is unavailable; failed to update\n")
    ctrl, mgr, gh, admin = unity_rig(CI(secrets_present=SECRETS, log=log,
                                        jobs={"licence": "success", "test": "failure", "web": "skipped", "uwp": "skipped"}))
    errs = (await mgr.unity.facts(5, static_ok(), "web"))["ci"]["errors"]
    assert errs[0].startswith("docker: Error response from daemon: manifest for") and "exit code 125" in errs[1]
    assert not any("Access token" in e for e in errs)          # harmless shutdown noise of every Unity run


@pytest.mark.asyncio
async def test_xbox_build_hands_the_unsigned_package_to_the_workspace(unity_rig):
    ctrl, mgr, gh, admin = unity_rig(CI(mode="xbox", secrets_present=SECRETS))
    xf = await mgr.unity.facts(5, static_ok(), "xbox")
    b = xf["build"]
    assert xf["ci"]["branch"] == "nova-ci/xbox/task-5"
    assert b["ok"] is True and b["stage"] == "package" and b["version"] == "1.0.12.0" and b["engine_id"] == "unity6"
    assert b["package_sha256"] == hashlib.sha256(b"APPX" * 100).hexdigest() and xf["package"] == "Kinetic_1.0.12.0_x64.appx"
    assert b["dependencies"] == ["dependencies/Microsoft.VCLibs.x64.14.00.appx"]
    assert unity_rig.uploads["xbox-package"] == b"APPX" * 100
    assert statuses(xf)["xbox_build"] == "passed"
    assert reg.engine_of({"build": b}) == "unity6"


@pytest.mark.asyncio
async def test_licence_is_write_only_and_becomes_sealed_repository_secrets(unity_rig):
    from nacl import public
    ci = CI()
    ctrl, mgr, gh, admin = unity_rig(ci)
    r = await admin.post("/autopilot/api/xbox/unity", headers=WRITE, json={"licence": "nope", "email": "a@b.c", "password": "x"})
    assert r.status_code == 400 and "Unity_lic.ulf" in r.json()["message"]
    r = await admin.post("/autopilot/api/xbox/unity", headers=ADMIN,
                         json={"licence": LICENCE, "email": "owner@example.com", "password": "pw-123"})
    assert r.status_code in (401, 403)                                           # writes need the CSRF guard
    r = await admin.post("/autopilot/api/xbox/unity", headers=WRITE,
                         json={"licence": LICENCE, "email": "owner@example.com", "password": "pw-123"})
    assert r.status_code == 200, r.text
    st = (await admin.get("/autopilot/api/xbox/unity", headers=ADMIN)).json()
    blob = json.dumps(st)
    assert st["saved"] and st["email"] == "ow…@example.com"
    assert "pw-123" not in blob and "DeveloperData" not in blob and "owner@" not in blob
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["ci"]["secrets"]["set_by_nova"] and sorted(ci.put) == sorted(SECRETS)
    box = public.SealedBox(ci.key)
    opened = {k: box.decrypt(base64.b64decode(v["encrypted_value"])).decode() for k, v in ci.put.items()}
    assert opened == {"UNITY_LICENSE": LICENCE, "UNITY_EMAIL": "owner@example.com", "UNITY_PASSWORD": "pw-123"}
    assert all(v["key_id"] == "k1" for v in ci.put.values())
    assert not any("pw-123" in json.dumps(e) for e in ctrl.db.events(50))
    ci.put.clear()
    await mgr.unity.facts(5, static_ok(), "web")
    assert not ci.put                                                             # unchanged credentials: written once
    assert "o/r" in (await admin.get("/autopilot/api/xbox/unity", headers=ADMIN)).json()["secrets"]
    r = await admin.delete("/autopilot/api/xbox/unity", headers=WRITE)
    assert r.status_code == 200 and r.json()["saved"] is False


def test_licence_file_shape():
    assert licence_looks_valid(LICENCE)
    assert not licence_looks_valid("") and not licence_looks_valid("<License></License>")


# ── xbox ingest, registry and prompt ───────────────────────────────────────────────────────────────────────────────
def test_registry_never_claims_a_unity_build_or_hardware_result():
    data = reg.registry()
    u = next(e for e in data["engines"] if e["id"] == "unity6")
    assert not u["hardware_verified"]
    assert all(c["status"] not in ("build_verified", "hardware_verified") for c in u["capabilities"].values())
    assert "owner" in u["licence"]
    assert reg.choose("make me a Unity game with ragdolls") == "unity6"
    assert reg.choose("a community website") is None
    assert "nova-unity" in reg.prompt_summary()
    a = (ROOT / "autopilot" / "app" / "intelligence" / "engines.json").read_bytes()
    assert a == (ROOT / "docs" / "intelligence" / "engines.json").read_bytes()


def test_unity_skill_is_offered_only_for_unity_work():
    skills = json.loads((ROOT / "autopilot" / "app" / "intelligence" / "workflow.json").read_text())
    blob = json.dumps(skills)
    assert "nova-unity-game" in blob
    assert (ROOT / "agent" / "skills" / "nova-unity-game" / "SKILL.md").is_file()
    assert len((ROOT / "agent" / "skills" / "nova-unity-game" / "SKILL.md").read_text()) < 9000


# ── large Unity assets: listed lazily by the workspace, uploaded to GitHub one file at a time ──────────────────────────
def test_runner_lists_large_files_lazily_and_serves_only_changed_ones(tmp_path):
    """Owner report 2026-12-06: "changed file too large to publish: Assets/Resources/ALS/Models/Mannequin_UAL1.fbx"."""
    spec = importlib.util.spec_from_file_location("agent_runner_lazy", ROOT / "agent" / "runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    repo = tmp_path / "repo"
    (repo / "Assets").mkdir(parents=True)
    (repo / "README.md").write_text("game")
    (repo / "secret.txt").write_text("unchanged")
    g = lambda *a: runner.git(str(repo), *a)              # noqa: E731
    g("init", "-q", "-b", "main")
    g("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "clone")
    runner.base(str(repo))
    big = os.urandom(runner.MAX_FILE + 1024)
    (repo / "Assets" / "Mannequin_UAL1.fbx").write_bytes(big)
    (repo / "Assets" / "Player.cs").write_text("class Player {}")
    (repo / "README.md").unlink()
    g("add", "-A")
    with pytest.raises(RuntimeError, match="too large"):
        runner.changed_files(str(repo))                   # the old, all-inline list keeps its limits
    files = {f["path"]: f for f in runner.changed_files(str(repo), lazy=True)}
    assert files["README.md"] == {"path": "README.md", "deleted": True}
    assert base64.b64decode(files["Assets/Player.cs"]["content_b64"]) == b"class Player {}"
    assert files["Assets/Mannequin_UAL1.fbx"] == {"path": "Assets/Mannequin_UAL1.fbx", "mode": "100644",
                                                  "size": len(big), "fetch": True}
    assert runner.changed_blob(str(repo), "Assets/Mannequin_UAL1.fbx") == big
    for bad in ("secret.txt", "../repo/secret.txt", "/etc/passwd", "Assets/../secret.txt", ".git/config"):
        assert runner.changed_blob(str(repo), bad) is None
    huge = repo / "Assets" / "Huge.bin"
    with open(huge, "wb") as f:
        f.truncate(runner.LAZY_MAX_FILE + 1)
    g("add", "-A")
    with pytest.raises(RuntimeError, match="Git LFS"):
        runner.changed_files(str(repo), lazy=True)


@pytest.mark.asyncio
async def test_large_files_reach_github_one_at_a_time(unity_rig):
    ci = CI(secrets_present=SECRETS)
    ctrl, mgr, gh, admin = unity_rig(ci)
    big = os.urandom(3 * 1024 * 1024)
    unity_rig.lazy["files"] = [
        {"path": "Assets/Game/Player.cs", "mode": "100644", "content_b64": base64.b64encode(b"class P {}").decode()},
        {"path": "Assets/Resources/ALS/Models/Mannequin_UAL1.fbx", "mode": "100644", "size": len(big), "fetch": True}]
    unity_rig.lazy["blobs"] = {"Assets/Resources/ALS/Models/Mannequin_UAL1.fbx": big}
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["ci"]["ran"] and unity_rig.lazy["queries"] == ["1"]
    assert unity_rig.lazy["fetched"] == ["Assets/Resources/ALS/Models/Mannequin_UAL1.fbx"]
    blobs = [c[2] for c in gh.calls if c[1].endswith("/git/blobs")]
    assert [base64.b64decode(b["content"]) for b in blobs] == [b"class P {}", big]
    assert sum(1 for c in gh.calls if c[1].endswith("/git/commits")) == 1     # uploaded once, then the branch moved
    unity_rig.lazy["blobs"] = {"Assets/Resources/ALS/Models/Mannequin_UAL1.fbx": big[:-1]}   # changed meanwhile
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert xf["ci"]["ran"] is False and "changed while it was being published" in xf["ci"]["reason"]


def test_unity_games_are_not_asked_for_a_preview_page():
    """Owner report 2026-12-06: "Page in a real browser: missing" on a Unity game. Its WebGL template is a web file,
    but the browser evidence is the CI build played by nova-webcheck, not a preview page."""
    xf = static_ok()
    xf.update(ci={"ran": True, "mode": "web", "jobs": [{"name": "test", "conclusion": "success"},
                                                       {"name": "web", "conclusion": "success"}]},
              tests={"ran": True, "ok": True, "passed": 3, "total": 3, "modes": ["editmode", "playmode"]},
              web={"ok": True, "files": 6, "bytes": 1, "runtime": {"ran": True, "ok": True, "verdict": "healthy",
                                                                   "errors": {"total": 0}, "phases": []}})
    facts = {"changed": ["game/Assets/WebGLTemplates/Nova/index.html", "game/Assets/Game/Player.cs"], "xbox": xf}
    v = qa.judge({"criteria": [], "needs": {"browser": True}}, {}, facts, "done", xbox=True)
    ids = {c["id"]: c["status"] for c in v["checks"]}
    assert "browser" not in ids and ids["unity_web_build"] == "passed" and ids["web_runtime_health"] == "passed"
    godot = dict(facts, xbox={"ran": True, "engine": "godot3"})
    assert "browser" in {c["id"] for c in qa.judge({"criteria": [], "needs": {}}, {}, godot, "done", xbox=True)["checks"]}


def test_a_compile_error_is_corrected_even_when_the_agent_wrote_partial():
    """Task 56: the agent wrote STATUS: PARTIAL (Unity cannot run in its workspace) and a one-line CS0102 then waited
    hours for the owner. Code that does not compile is corrected automatically; other PARTIAL results still wait."""
    xf = static_ok()
    xf.update(ci={"ran": True, "mode": "web", "failure": "compile",
                  "errors": ["Assets/Game/PlaygroundWorld.cs(217,21): error CS0102: 'PlaygroundWorld' already contains 'Props'"],
                  "jobs": [{"name": "test", "conclusion": "failure"}, {"name": "web", "conclusion": "skipped"}]})
    broken = {"changed": ["game/Assets/Game/PlaygroundWorld.cs"], "xbox": xf}
    v = qa.judge({"criteria": [], "needs": {}}, {}, broken, "PARTIAL", xbox=True)
    assert v["delivery"] == "failed" and v["correctable"]
    prompt = qa.correction_prompt(v, 1, 2, [], False)
    assert "CS0102" in prompt and "nova-unity check" in prompt and "playwright-cli" not in prompt
    tests_fail = static_ok()
    tests_fail.update(ci={"ran": True, "mode": "web", "failure": "tests",
                          "jobs": [{"name": "test", "conclusion": "failure"}, {"name": "web", "conclusion": "skipped"}]},
                      tests={"ran": True, "ok": False, "failed": 1, "failures": ["MenuTests.Opens"]})
    v = qa.judge({"criteria": [], "needs": {}}, {}, {"changed": [], "xbox": tests_fail}, "PARTIAL", xbox=True)
    assert v["delivery"] == "failed" and not v["correctable"]       # a failing test in a PARTIAL result: the owner decides
    assert qa.judge({"criteria": [], "needs": {}}, {}, broken, "COMPLETE", xbox=True)["correctable"]


def test_a_verification_that_could_not_run_says_why():
    """Owner report 2026-12-06: Activity showed "NOVA verification: unverified — " with nothing after the dash."""
    v = {"delivery": "unverified", "checks": [], "criteria": [],
         "blockers": ["the verification could not run: agent workspace unreachable (ConnectTimeout)"]}
    assert "agent workspace unreachable" in qa.summary(v)


def test_ci_failures_are_classified():
    from app.unity import classify
    ok = [{"name": "test", "conclusion": "success"}]
    bad = [{"name": "web", "conclusion": "failure", "failed_steps": ["Run game-ci/unity-builder@v5"]}]
    assert classify(ok, []) == ""
    assert classify(bad, ["Assets/Game/Boat.cs(3,9): error CS0103: The name 'x' does not exist"]) == "compile"
    assert classify(bad, ["docker: Error response from daemon: manifest unknown"]) == "infrastructure"
    assert classify(bad, ["No space left on device"]) == "infrastructure"
    assert classify(bad, [], {"failed": 2}) == "tests"
    assert classify([{"name": "web", "conclusion": "failure", "failed_steps": ["Free disk space for the Unity image"]}], []) == "infrastructure"
    assert classify([{"name": "web", "conclusion": "cancelled", "failed_steps": []}], []) == "infrastructure"
    assert classify(bad, ["##[error]The process '/usr/bin/docker' failed with exit code 2"]) == ""   # unknown: not retried


@pytest.mark.asyncio
async def test_an_infrastructure_failure_is_retried_once_and_never_blamed_on_the_code(unity_rig):
    infra = "2026-12-07T07:00:00Z docker: Error response from daemon: manifest unknown"
    ci = CI(secrets_present=SECRETS, jobs={"licence": "success", "test": "success", "web": "failure", "uwp": "skipped"},
            log=infra, rerun_fixes=True)
    ctrl, mgr, gh, admin = unity_rig(ci)
    xf = await mgr.unity.facts(5, static_ok(), "web")
    assert ci.reruns == 1 and xf["ci"]["retried"] == 1 and xf["ci"]["conclusion"] == "success" and not xf["ci"]["failure"]
    assert statuses(xf)["unity_ci"] != "unavailable" if "unity_ci" in statuses(xf) else True

    ci2 = CI(secrets_present=SECRETS, jobs={"licence": "success", "test": "success", "web": "failure", "uwp": "skipped"},
             log=infra, rerun_fixes=False)
    ctrl, mgr, gh, admin = unity_rig(ci2)
    xf2 = await mgr.unity.facts(5, static_ok(), "web")
    assert ci2.reruns == 1 and xf2["ci"]["failure"] == "infrastructure" and "not the game's code" in xf2["ci"]["reason"]
    assert statuses(xf2)["unity_ci"] == "unavailable"            # a blocker, not a correction for the agent

    ci3 = CI(secrets_present=SECRETS, jobs={"licence": "success", "test": "failure", "web": "skipped", "uwp": "skipped"},
             log="Assets/Game/A.cs(1,1): error CS1002: ; expected")
    ctrl, mgr, gh, admin = unity_rig(ci3)
    xf3 = await mgr.unity.facts(5, static_ok(), "web")
    assert ci3.reruns == 0 and xf3["ci"]["failure"] == "compile"


def test_adopt_refuses_a_kit_without_the_live_bridge(tmp_path):
    """A Nova WebGL template without nova-live.js only fails after the whole Unity build: refuse at adopt time."""
    proj = tmp_path / "game"
    (proj / "ProjectSettings").mkdir(parents=True)
    (proj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.3.10f1\n")
    (proj / "Assets").mkdir()
    env = dict(os.environ, NOVA_LIVE_JS=str(tmp_path / "missing.js"))
    r = subprocess.run([sys.executable, str(TOOL), "adopt", str(proj)], capture_output=True, text=True, env=env)
    assert r.returncode != 0
    assert "nova-live.js" in (r.stderr + r.stdout)
    assert not (proj / "Assets" / "WebGLTemplates" / "Nova" / "nova-live.js").exists()
