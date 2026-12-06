"""Godot 3.6 engine for native Xbox games (docs/XBOX-ENGINES.md): project validation, the pinned installer, the
headless gameplay tests and the real UWP export → audit → package of PROVING GROUND. No console is involved: these
prove the build pipeline only, never execution on an Xbox."""
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from test_agent import ADMIN, agents, wait_final  # noqa: F401  (agents is a fixture)

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-xbox"
ENGINE = ROOT / "agent" / "xbox" / "engines" / "godot3"
TEMPLATE = ROOT / "agent" / "xbox" / "games" / "proving-ground"


def load(path: Path, name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def godot_home() -> Path:
    return Path(os.environ.get("NOVA_GODOT_HOME", "/opt/godot"))


def toolchain() -> Path:
    return Path(os.environ.get("NOVA_XBOX_TOOLCHAIN", "/opt/llvm-mingw"))


needs_godot = pytest.mark.skipif(
    not (godot_home() / "godot").exists() and os.environ.get("NOVA_GODOT_REQUIRED") != "1",
    reason="Godot 3.6 not installed (CI installs it with engines/godot3/fetch.py and sets NOVA_GODOT_REQUIRED=1)")
needs_uwp = pytest.mark.skipif(
    not (toolchain() / "bin" / "x86_64-w64-mingw32uwp-clang").exists() and os.environ.get("NOVA_XBOX_REQUIRED") != "1",
    reason="llvm-mingw not installed")


def cli(*args, env_extra=None):
    env = dict(os.environ)
    env.setdefault("NOVA_XBOX_PYTHON", sys.executable)
    env.update(env_extra or {})
    p = subprocess.run([sys.executable, str(TOOL), "--json", *args], capture_output=True, text=True, env=env, timeout=1500)
    return p.returncode, json.loads(p.stdout[p.stdout.index("{"):])


# ── pins and project rules ─────────────────────────────────────────────────────────────────────────────────────────
def test_engine_is_pinned_to_official_hashes():
    spec = json.loads((ENGINE / "engine.json").read_text())
    assert spec["version"] == "3.6-stable" and spec["licence"] == "MIT"
    ed, tp = spec["downloads"]["editor"], spec["downloads"]["templates"]
    assert ed["url"].startswith("https://github.com/godotengine/godot-builds/releases/download/3.6-stable/")
    assert len(ed["sha512"]) == 128 and len(tp["sha512"]) == 128
    assert set(tp["members"]) == {"templates/uwp_x64_release.zip", "templates/uwp_x64_debug.zip"}
    assert all(len(v) == 64 for v in tp["members"].values())
    assert (ENGINE / "native" / "include" / "gdnative_api_struct.gen.h").is_file()
    assert "MIT" in (ENGINE / "native" / "include" / "LICENSE.md").read_text()


def test_godot_project_rules(tmp_path):
    nx = load(TOOL, "nova_xbox_e")
    d = tmp_path / "g"
    shutil.copytree(TEMPLATE, d)
    p = nx.load_project(d)
    assert p["engine"] == "godot3" and p["godot"]["native"]["library"] == "nova_native"
    cfg = json.loads((d / "nova-xbox.json").read_text())
    for bad, msg in [({"engine": "unity"}, "engine must be one of"),
                     ({"godot": {"project": "../x"}}, "godot.project"),
                     ({"godot": {"project": "game", "native": {"library": "Bad Name"}}}, "godot.native.library"),
                     ({"godot": {"project": "game", "tests": "/etc/passwd"}}, "godot.tests")]:
        (d / "nova-xbox.json").write_text(json.dumps(cfg | bad))
        with pytest.raises(nx.ProjectError, match=msg):
            nx.load_project(d)


def test_export_preset_carries_identity_version_and_drops_tests():
    nx = load(TOOL, "nova_xbox_e")
    p = nx.load_project(TEMPLATE)
    text = nx.godot_presets(p, "1.0.0.7")
    assert 'package/unique_name="Nova.ProvingGround"' in text and f'package/publisher="{nx.PUBLISHER}"' in text
    assert "version/revision=7" in text and 'exclude_filter="tests/*"' in text and 'platform="UWP"' in text
    assert 'exclude_filter=""' in nx.godot_presets(p, "1.0.0.0", tests=True)


def test_doctor_requires_godot_only_for_godot_projects(tmp_path):
    empty = {"NOVA_GODOT_HOME": str(tmp_path / "none")}
    code, out = cli("doctor", "--project", str(TEMPLATE), env_extra=empty)
    assert out["engine"] == "godot3" and any("godot3" in m for m in out["missing"]) and code == 2 and not out["ok"]
    code, out = cli("engines", env_extra=empty)
    assert out["engines"]["godot3"]["installed"] is False and out["engines"]["godot3"]["version"] == "3.6-stable"


def test_godot_build_without_godot_is_a_toolchain_blocker(tmp_path):
    code, out = cli("build", str(TEMPLATE), "--out", str(tmp_path / "o"), env_extra={"NOVA_GODOT_HOME": str(tmp_path / "none")})
    assert code == 2 and out["stage"] == "toolchain" and out["app_id"] == "App" and not out["ok"]


def test_vclibs_runtime_is_allowed_only_when_declared():
    nx = load(TOOL, "nova_xbox_e")
    assert {"vcruntime140_app.dll", "msvcp140_app.dll", "vccorlib140_app.dll"} <= nx.VCLIBS_DLLS
    assert not nx.ALLOWED_DLLS.match("vcruntime140_app.dll")      # the lightweight kit never gets it


# ── the pinned installer ───────────────────────────────────────────────────────────────────────────────────────────
class RangeHandler(http.server.BaseHTTPRequestHandler):
    blob = b""

    def _send(self, body: bytes, status=200, extra=None):
        self.send_response(status)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(self.blob)

    def do_GET(self):
        rng = self.headers.get("Range")
        if rng:
            a, b = rng.split("=")[1].split("-")
            self._send(self.blob[int(a):int(b) + 1], 206)
        else:
            self._send(self.blob)

    def log_message(self, *a):
        pass


def test_installer_reads_only_the_pinned_members_and_rejects_a_wrong_hash():
    fetch = load(ENGINE / "fetch.py", "godot_fetch")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("templates/uwp_x64_release.zip", b"R" * 5000)
        z.writestr("templates/other.zip", os.urandom(200000))
    RangeHandler.blob = buf.getvalue()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/t.tpz"
    try:
        good = hashlib.sha256(b"R" * 5000).hexdigest()
        got = fetch.remote_members(url, {"templates/uwp_x64_release.zip": good})
        assert got["templates/uwp_x64_release.zip"] == b"R" * 5000
        with pytest.raises(SystemExit, match="SHA-256 mismatch"):
            fetch.remote_members(url, {"templates/uwp_x64_release.zip": "0" * 64})
    finally:
        srv.shutdown()


# ── PROVING GROUND: the real engine pipeline ───────────────────────────────────────────────────────────────────────
@needs_godot
def test_proving_ground_headless_tests_pass(tmp_path):
    code, out = cli("init", str(tmp_path / "g"), "--template", "proving-ground")
    assert code == 0, out
    code, out = cli("test", str(tmp_path / "g"))
    assert code == 0 and out["ok"] and out["engine"] == "godot3", out.get("log", out)
    assert out["native"] is True and out["passed"] == out["total"] and out["total"] >= 30
    assert "native GDNative library loads" in out["log"] and "the impact dents the body mesh" in out["log"]


@needs_godot
@needs_uwp
def test_proving_ground_exports_audits_and_packages_for_xbox(tmp_path):
    code, out = cli("build", str(TEMPLATE), "--build-number", "3", "--out", str(tmp_path / "o"))
    assert code == 0 and out["ok"], out.get("log", out)
    assert out["app_id"] == "App" and out["engine"]["id"] == "godot3" and out["version"] == "1.0.0.3"
    assert out["dependencies"] == ["Microsoft.VCLibs.140.00"]
    assert out["native"]["built"] and out["native"]["audit"]["ok"] and out["native"]["audit"]["appcontainer"]
    assert out["audit"]["ok"] and set(out["audit"]["files"]) >= {"godot.uwp.exe", "libEGL.dll", "libGLESv2.dll",
                                                                  "game/native/nova_native.dll"}
    assert out["inspect"]["ok"] and out["inspect"]["identity"]["Name"] == "Nova.ProvingGround"
    report = json.loads((tmp_path / "o" / "build.json").read_text())
    assert report["package_sha256"] == hashlib.sha256(Path(out["package"]).read_bytes()).hexdigest()
    names = zipfile.ZipFile(out["package"]).namelist()
    assert "godot.uwp.exe" in names and "game/native/nova_native.dll" in names and "game/project.binary" in names
    assert not any(n.startswith("game/tests/") for n in names)                 # headless tests are not shipped
    assert any(n.startswith("game/.import/vehicle-truck-red.glb") for n in names)   # the imported glTF truck
    manifest = zipfile.ZipFile(out["package"]).read("AppxManifest.xml").decode()
    assert 'Id="App"' in manifest and "Microsoft.VCLibs.140.00" in manifest
    # NOVA's controller signs it the same way as kit games
    from openappx.inspect import inspect_package
    from openappx.sign.signer import load_pfx, make_test_certificate, sign_package
    make_test_certificate(report["publisher"], tmp_path / "k.pfx", tmp_path / "k.cer")
    sign_package(Path(out["package"]), load_pfx(tmp_path / "k.pfx"), tmp_path / "signed.msix")
    assert inspect_package(tmp_path / "signed.msix") is not None


# ── Game Engine Registry (app/engines.py) ──────────────────────────────────────────────────────────────────────────
def test_registry_docs_copy_is_identical_and_capabilities_are_levelled():
    from app import engines
    a = (ROOT / "autopilot" / "app" / "intelligence" / "engines.json").read_bytes()
    assert a == (ROOT / "docs" / "intelligence" / "engines.json").read_bytes()
    data = engines.load()
    ids = [e["id"] for e in data["engines"]]
    assert ids == ["godot3", "kit", "unity6"]
    for e in data["engines"]:
        for name, cap in e["capabilities"].items():
            # hardware evidence is never written by hand: it only comes from the owner's confirmation
            assert cap["status"] in data["levels"] and cap["status"] != "hardware_verified", (e["id"], name)
    g = data["engines"][0]
    assert g["version"] == json.loads((ENGINE / "engine.json").read_text())["version"]
    for need in ("imported_meshes", "textures_materials", "spatial_audio", "physics", "runtime_mesh_deformation",
                 "dynamic_vertex_buffers", "controller_input", "vibration", "terrain", "save_data", "runtime_diagnostics"):
        assert g["capabilities"][need]["status"] != "unavailable", need
    assert {x["id"] for x in data["evaluated"]} >= {"godot4", "rbfx", "axmol", "directxtk", "ogre"}


class FakeDb:
    def __init__(self, rows):
        self.rows = rows

    def all(self, sql, args=()):
        return self.rows


def _row(i, engine, **stages):
    st = {k: {"status": v, "at": 1.0} for k, v in stages.items()}
    b = {"engine_id": engine, "engine": {"id": engine, "editor": "3.6.stable.official"}} if engine != "kit" else {}
    return {"id": i, "created": 1.0, "version": f"1.0.0.{i}", "stages": json.dumps(st), "facts": json.dumps({"build": b})}


def test_hardware_evidence_comes_only_from_the_owner_confirmation():
    from app import engines
    reg = engines.registry(FakeDb([_row(1, "godot3", package_validated="done", launched="done"), _row(2, "kit")]))
    g = next(e for e in reg["engines"] if e["id"] == "godot3")
    assert g["evidence"]["builds"] == 1 and g["evidence"]["launched"] == 1 and not g["hardware_verified"]
    assert "hardware_verified" not in g["summary"]           # launched is not confirmed
    reg = engines.registry(FakeDb([_row(1, "godot3", package_validated="done", launched="done", hardware_verified="done")]))
    g = next(e for e in reg["engines"] if e["id"] == "godot3")
    k = next(e for e in reg["engines"] if e["id"] == "kit")
    assert g["hardware_verified"] and g["capabilities"]["imported_meshes"]["status"] == "hardware_verified"
    assert g["capabilities"]["skeletal_animation"]["status"] == "engine_feature"   # never exercised: stays as is
    assert not k["hardware_verified"] and k["capabilities"]["imported_meshes"]["status"] == "unavailable"


def test_prompt_summary_tells_the_agent_which_engine_to_use():
    from app import engines
    text = engines.prompt_summary(FakeDb([]))
    assert "`godot3`" in text and "--template proving-ground" in text and "`kit`" in text and "not available" in text
    assert "not yet confirmed on the owner's Xbox" in text and "GDNative" in text and len(text) < 2800
    assert engines.choose("A truck game with imported 3D models and engine sound") == "godot3"
    assert engines.choose("A maze of boxes") is None


async def test_xbox_requests_get_the_engine_registry_and_the_api_serves_it(agents, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = (await mgr.create("Build a native Xbox game: drive an imported 3D truck with engine sound.", "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert "Game engines NOVA can build for Xbox" in runner.meta["prompt"] and "proving-ground" in runner.meta["prompt"]
    r = await admin.get("/autopilot/api/xbox/engines", headers=ADMIN)
    assert r.status_code == 200 and [e["id"] for e in r.json()["engines"]] == ["godot3", "kit", "unity6"]
    assert (await admin.get("/autopilot/api/xbox/engines")).status_code in (401, 403)
    other = (await mgr.create("Add a health endpoint and tests", "vellur-coder"))["id"]
    await wait_final(mgr, other)
    assert "Game engines NOVA can build" not in runner.meta["prompt"]
