"""Game Asset Intelligence: `agent/nova-assets` and the curated CC0 index (docs/GAMECRAFT.md).

Downloads are served by a local HTTP server; nothing here reaches the internet."""
import hashlib
import http.server
import io
import json
import re
import shutil
import struct
import subprocess
import threading
import zipfile
from pathlib import Path

import pytest

from test_xbox_engines import load

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "agent" / "nova-assets"
INDEX = ROOT / "agent" / "xbox" / "assets" / "index.json"


def glb(doc: dict) -> bytes:
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    return b"glTF" + struct.pack("<II", 2, 20 + len(js)) + struct.pack("<I", len(js)) + b"JSON" + js


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


PACK = make_zip({
    "Kit/License.txt": "License: CC0 1.0 Universal",
    "Kit/glTF/Robot.glb": glb({"asset": {"version": "2.0"}, "meshes": [{}], "skins": [{}],
                               "animations": [{"name": "Armature|Idle"}, {"name": "Armature|Run"}, {"name": "Armature|Death"}],
                               "materials": [{"pbrMetallicRoughness": {"metallicFactor": 1.0}}],
                               "images": [{"uri": "Textures/colormap.png"}]}),
    "Kit/glTF/Textures/colormap.png": b"\x89PNG fake",
    "Kit/glTF/Crate.gltf": json.dumps({"asset": {"version": "2.0"}, "meshes": [{}], "buffers": [{"uri": "Crate.bin"}],
                                       "images": [{"uri": "T_Crate.png"}]}),
    "Kit/glTF/Crate.bin": b"\0" * 64,
    "Kit/glTF/T_Crate.png": b"\x89PNG crate",
    "Kit/glTF/Evil.gltf": json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "../../../../escape.bin"}]}),
})
PH_GLTF = json.dumps({"asset": {"version": "2.0"}, "meshes": [{}], "buffers": [{"uri": "rock.bin"}]}).encode()
PH_BIN = b"\1" * 32
ACG = make_zip({"Metal01_1K-JPG_Color.jpg": b"c", "Metal01_1K-JPG_NormalGL.jpg": b"n", "Metal01_1K-JPG_NormalDX.jpg": b"x",
                "Metal01_1K-JPG_Roughness.jpg": b"r", "Metal01.usda": b"usd"})
md5 = lambda b: hashlib.md5(b).hexdigest()


@pytest.fixture
def server():
    routes = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = routes.get(self.path.split("?")[0])
            if callable(body):
                body = body(self.path)
            if body is None:
                self.send_response(404); self.end_headers(); return
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    routes["/kit.zip"] = PACK
    routes["/ph/info/rock_01"] = json.dumps({"name": "Rock 01", "type": 2, "authors": {"Someone": "All"}, "polycount": 900}).encode()
    routes["/ph/files/rock_01"] = json.dumps({"gltf": {"1k": {"gltf": {
        "url": f"{base}/dl/rock_01_1k.gltf", "md5": md5(PH_GLTF), "size": len(PH_GLTF),
        "include": {"rock.bin": {"url": f"{base}/dl/rock.bin", "md5": md5(PH_BIN), "size": len(PH_BIN)}}}}}}).encode()
    routes["/ph/assets"] = json.dumps({"rock_01": {"name": "Rock 01", "tags": ["stone"], "categories": ["rocks"], "download_count": 5},
                                       "chair": {"name": "Chair", "tags": [], "categories": ["furniture"]}}).encode()
    routes["/dl/rock_01_1k.gltf"] = PH_GLTF
    routes["/dl/rock.bin"] = PH_BIN
    routes["/acg"] = lambda p: json.dumps({"foundAssets": [{"assetId": "Metal01", "displayName": "Metal 01", "downloadFolders": {"default": {
        "downloadFiletypeCategories": {"zip": {"downloads": [
            {"attribute": "1K-JPG", "downloadLink": f"{base}/acg-dl/Metal01_1K-JPG.zip", "fileName": "Metal01_1K-JPG.zip", "size": len(ACG)}]}}}}}]}).encode()
    routes["/acg-dl/Metal01_1K-JPG.zip"] = ACG
    yield base, routes
    httpd.shutdown()


@pytest.fixture
def tool(server, tmp_path, monkeypatch):
    base, routes = server
    index = json.loads(INDEX.read_text())
    index["packs"].append({"id": "test-kit", "title": "Test Kit", "author": "Tester", "licence": "CC0-1.0",
                           "licence_file": "Kit/License.txt", "url": f"{base}/kit.zip", "sha256": hashlib.sha256(PACK).hexdigest(),
                           "bytes": len(PACK), "root": "Kit/glTF/", "formats": ["glb", "gltf"], "godot3": "ready: test",
                           "kinds": ["characters", "props"], "tags": ["robot", "crate"], "contents": {"characters": "Robot"},
                           "animated": {"Robot.glb": ["Idle", "Run", "Death"]}, "proven_in": []})
    (tmp_path / "index.json").write_text(json.dumps(index))
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1,localhost")
    monkeypatch.setenv("NOVA_ASSETS_INDEX", str(tmp_path / "index.json"))
    monkeypatch.setenv("NOVA_ASSETS_CACHE", str(tmp_path / "cache"))
    mod = load(TOOL, "nova_assets_t")
    monkeypatch.setattr(mod, "POLYHAVEN_API", f"{base}/ph")
    monkeypatch.setattr(mod, "AMBIENTCG_API", f"{base}/acg")
    proj = tmp_path / "game"
    proj.mkdir()

    def run(*args):
        import contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mod.main(["--json", *args])
        return code, json.loads(out.getvalue())
    run.mod, run.proj, run.routes, run.base = mod, proj, routes, base
    return run


# ── the curated index ──────────────────────────────────────────────────────────────────────────────────────────────
def test_every_indexed_pack_is_pinned_cc0_and_godot_annotated():
    index = json.loads(INDEX.read_text())
    ids = [p["id"] for p in index["packs"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 7
    rejected = {r["sha256"] for r in index["rejected"]}
    for p in index["packs"]:
        if p.get("git"):
            assert re.fullmatch(r"[0-9a-f]{40}", p["commit"]) and p["include"] and p["git"].startswith("https://"), p["id"]
        else:
            assert re.fullmatch(r"[0-9a-f]{64}", p["sha256"]) and p["sha256"] not in rejected, p["id"]
        assert p["licence"] == "CC0-1.0" and p["url"].startswith("https://")
        assert p.get("licence_file") or p.get("licence_evidence"), p["id"]
        assert p["godot3"].split(":")[0] in ("ready", "needs conversion"), p["id"]
        assert p["kinds"] and p["formats"] and p["bytes"] > 0
    assert all(o["licence"] == "CC0-1.0" for o in index["online"])
    # The packs NEXUS 0.3 ships come from here (proven_in), so a new game can reuse what is known to work in Godot 3.6.
    assert {"quaternius-space-kit", "kenney-blaster-kit", "quaternius-scifi-megakit", "kenney-scifi-sounds", "kenney-starter-kit-fps"} <= {
        p["id"] for p in index["packs"] if p["proven_in"]}


def test_search_ranks_godot_ready_packs_and_shows_matching_clips(tool):
    code, res = tool("search", "robot", "animated")
    assert code == 0 and res["results"]
    assert res["results"][0]["godot3"] == "ready"
    code, res = tool("search", "enemy", "--kind", "enemies")
    hit = next(r for r in res["results"] if r["id"] == "quaternius-space-kit")
    assert any("Enemy Large" in m for m in hit["matches"])
    code, res = tool("search", "xyzzy")
    assert res["results"] == [] and "--online" in res["hint"]


def test_fetch_verifies_the_hash_and_discards_a_tampered_download(tool):
    code, res = tool("fetch", "test-kit")
    assert code == 0 and res["verified"] == "sha256" and res["files"] >= 5
    code, res = tool("list", "test-kit", "--glob", "*robot*")
    assert res["files"] == ["Robot.glb"]
    tool.routes["/kit.zip"] = PACK + b"tampered"
    for f in (Path(tool.mod.cache_dir()) / "test-kit").glob("*"):
        f.unlink()
    code, res = tool("fetch", "test-kit")
    assert code == 1 and "SHA-256 mismatch" in res["error"]
    assert not list((Path(tool.mod.cache_dir()) / "test-kit").glob("*"))


def test_rejected_and_unknown_sources_are_refused(tool):
    rej = json.loads(INDEX.read_text())["rejected"][0]
    code, res = tool("fetch", rej["url"])
    assert code == 2 and "refused" in res["error"]
    assert tool("fetch", "nope:thing")[0] == 2 and tool("fetch", "not-a-pack")[0] == 2


def test_import_copies_referenced_files_and_writes_ledger_and_credits(tool):
    code, res = tool("import", "test-kit", "Robot.glb", "--as", "enemies/robot.glb", "--to", "game/assets", "--project", str(tool.proj))
    assert code == 0, res
    assert res["imported"] == ["game/assets/enemies/robot.glb", "game/assets/enemies/Textures/colormap.png"]
    assert res["models"]["game/assets/enemies/robot.glb"] == {"meshes": 1, "skinned": True, "clips": ["Idle", "Run", "Death"]}
    assert any("metallic" in h for h in res["godot3_hints"]) and any("set loop on Idle, Run" in h for h in res["godot3_hints"])
    code, res = tool("import", "test-kit", "Crate.gltf", "--to", "game/assets/props", "--project", str(tool.proj))
    assert sorted(res["imported"]) == ["game/assets/props/Crate.bin", "game/assets/props/Crate.gltf", "game/assets/props/T_Crate.png"]
    led = json.loads((tool.proj / "assets.lock.json").read_text())
    e = next(x for x in led["files"] if x["path"] == "game/assets/props/Crate.bin")
    assert e["source"] == "test-kit" and e["member"] == "Kit/glTF/Crate.bin" and e["licence"] == "CC0-1.0"
    assert e["sha256"] == hashlib.sha256(b"\0" * 64).hexdigest() and e["archive_sha256"] == hashlib.sha256(PACK).hexdigest()
    credits = (tool.proj / "CREDITS.md").read_text()
    assert "Test Kit" in credits and "Tester" in credits and credits.count("nova-assets:begin") == 1
    code, res = tool("check", "--project", str(tool.proj))
    assert code == 0 and res["ok"] and res["files"] == 5 and res["licences"] == ["CC0-1.0"]


def test_import_refuses_paths_that_escape_the_project(tool):
    code, res = tool("import", "test-kit", "Evil.gltf", "--to", "game/assets", "--project", str(tool.proj))
    assert code == 1 and "unsafe path" in res["error"]
    assert not (tool.proj.parent / "escape.bin").exists()
    code, res = tool("import", "test-kit", "Robot.glb", "--to", "../outside", "--project", str(tool.proj))
    assert code == 2 and "outside the project" in res["error"]


def test_check_catches_changes_missing_files_untracked_files_and_stale_credits(tool):
    tool("import", "test-kit", "Crate.gltf", "--to", "game/assets/props", "--project", str(tool.proj))
    tex = tool.proj / "game/assets/props/T_Crate.png"
    tex.write_bytes(b"resized")
    (tool.proj / "game/assets/props/mystery.png").write_bytes(b"?")
    (tool.proj / "game/assets/props/Crate.bin").unlink()
    code, res = tool("check", "--project", str(tool.proj))
    assert code == 1 and not res["ok"]
    assert any("changed since import" in p and "T_Crate.png" in p for p in res["problems"])
    assert any(p == "missing: game/assets/props/Crate.bin" for p in res["problems"])
    assert res["untracked"] == ["game/assets/props/mystery.png"]
    # A deliberate change is recorded, and the credits say what changed.
    code, res = tool("note", "game/assets/props/T_Crate.png", "--modified", "resized to 1024 px", "--project", str(tool.proj))
    assert code == 0
    assert "resized to 1024 px" in (tool.proj / "CREDITS.md").read_text()
    tool("import", "test-kit", "Crate.gltf", "--to", "game/assets/props", "--project", str(tool.proj))
    tex.write_bytes(b"resized")
    tool("note", "game/assets/props/T_Crate.png", "--modified", "resized to 1024 px", "--project", str(tool.proj))
    (tool.proj / "CREDITS.md").write_text("# hand edited\n")
    code, res = tool("check", "--project", str(tool.proj))
    assert any("CREDITS.md" in p for p in res["problems"])
    assert tool("credits", "--project", str(tool.proj))[0] == 0
    code, res = tool("check", "--project", str(tool.proj))
    assert code == 0 and res["ok"] and res["warnings"]
    # A file the project made itself is recorded as original work, which clears the warning.
    code, res = tool("note", "game/assets/props/mystery.png", "--original", "--modified", "generated glow sprite", "--project", str(tool.proj))
    assert code == 0 and res["original"]
    code, res = tool("check", "--project", str(tool.proj))
    assert code == 0 and res["ok"] and not res["warnings"] and "own work" in res["licences"]
    assert "Original work in this project" in (tool.proj / "CREDITS.md").read_text()


def test_check_without_a_ledger_reports_that_it_did_not_run(tool):
    code, res = tool("check", "--project", str(tool.proj))
    assert code == 0 and res["ran"] is False and res["ok"] is None


def test_poly_haven_files_are_verified_against_the_published_md5(tool):
    code, res = tool("search", "stone", "--online", "--kind", "models")
    assert code == 0 and res["online"]["polyhaven"][0]["id"] == "polyhaven:rock_01"
    code, res = tool("import", "polyhaven:rock_01", "--to", "game/assets/rocks", "--project", str(tool.proj))
    assert code == 0, res
    assert sorted(res["imported"]) == ["game/assets/rocks/rock_01/rock.bin", "game/assets/rocks/rock_01/rock_01_1k.gltf"]
    led = json.loads((tool.proj / "assets.lock.json").read_text())
    assert {e["source"] for e in led["files"]} == {"polyhaven:rock_01@1k"} and all(e["url"] == "https://polyhaven.com/a/rock_01" for e in led["files"])
    tool.routes["/dl/rock.bin"] = b"corrupt"
    import shutil
    shutil.rmtree(Path(tool.mod.cache_dir()) / "polyhaven")
    code, res = tool("fetch", "polyhaven:rock_01")
    assert code == 1 and "MD5 mismatch" in res["error"]


def test_ambientcg_materials_keep_only_the_maps_godot_uses(tool):
    code, res = tool("import", "ambientcg:Metal01", "--to", "game/assets/materials", "--project", str(tool.proj))
    assert code == 0, res
    names = sorted(Path(p).name for p in res["imported"])
    assert names == ["Metal01_1K-JPG_Color.jpg", "Metal01_1K-JPG_NormalGL.jpg", "Metal01_1K-JPG_Roughness.jpg"]
    assert any("NormalGL" in h for h in res["godot3_hints"])


def test_the_agent_image_and_ci_ship_the_tool():
    docker = (ROOT / "agent" / "Dockerfile").read_text()
    assert "COPY nova-assets /usr/local/bin/nova-assets" in docker and "COPY xbox /usr/local/share/nova/xbox" in docker
    assert "/usr/local/share/nova/xbox/assets/index.json" in TOOL.read_text()
    assert "agent/nova-assets" in (ROOT / ".github" / "workflows" / "ci.yml").read_text()


# ── quality gate ───────────────────────────────────────────────────────────────────────────────────────────────────
def _facts(assets, scene=None):
    return {"ran": True, "project": ".", "package": "G_1.0.0.1_x64.msix", "tests": {"ok": True, "ran": True, "passed": 3, "total": 3},
            "playtest": {"ok": True, "ran": True, "scenarios": [{"scenario": "smoke.json", "ok": True, "problems": [], "expects": [],
                                                                    "scene": scene or {"imported_meshes": 12, "textured_materials": 4}}]},
            "assets": assets,
            "build": {"ok": True, "stage": "packaged", "compiler": "godot 3.6", "version": "1.0.0.1",
                      "audit": {"ok": True, "dlls": [], "problems": []}, "package_bytes": 1000}}


def test_quality_gate_requires_a_clean_ledger_and_warns_when_imports_are_untraced():
    from app import quality as qa
    cl = {"criteria": [], "needs": {}}
    ok = {"ran": True, "ok": True, "files": 40, "sources": ["a", "b"], "licences": ["CC0-1.0"], "problems": [], "warnings": []}
    v = qa.judge(cl, {}, {"xbox": _facts(ok)}, "COMPLETE", xbox=True)
    c = next(x for x in v["checks"] if x["id"] == "xbox_assets")
    assert c["status"] == "passed" and c["mandatory"] and "40 files" in c["detail"]
    bad = dict(ok, ok=False, problems=["licence not allowed: game/a.png (CC-BY-NC)"])
    v = qa.judge(cl, {}, {"xbox": _facts(bad)}, "COMPLETE", xbox=True)
    assert v["delivery"] == "failed" and "xbox_assets" in v["failed"]
    v = qa.judge(cl, {}, {"xbox": _facts({"ran": False, "ok": None})}, "COMPLETE", xbox=True)
    c = next(x for x in v["checks"] if x["id"] == "xbox_assets")
    assert c["status"] == "warning" and not c["mandatory"] and "xbox_assets" not in v["failed"]
    v = qa.judge(cl, {}, {"xbox": _facts({"ran": False}, scene={"imported_meshes": 0})}, "COMPLETE", xbox=True)
    assert "xbox_assets" not in {x["id"] for x in v["checks"]}


def test_the_runner_checks_the_ledger_before_building():
    src = (ROOT / "agent" / "runner.py").read_text()
    i, j = src.index('res["tests"] = call(["test", proj]'), src.index('build = call(["build", proj')
    assert 'res["assets"] = asset_facts(proj, benv)' in src[i:j]
    assert '"check", "--project", proj' in src


@pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
def test_git_packs_are_pinned_to_a_commit_and_import_only_asset_folders(tool, tmp_path, monkeypatch):
    src = tmp_path / "kit-src"
    src.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(src), *a], check=True, capture_output=True, text=True).stdout.strip()   # noqa: E731
    run("init", "-q")
    (src / "sounds").mkdir()
    (src / "sounds" / "jump.ogg").write_bytes(b"OggS jump")
    (src / "sounds" / "jump.ogg.import").write_text("[remap]")
    (src / "scripts").mkdir()
    (src / "scripts" / "player.gd").write_text("extends Node  # MIT code, not an asset")
    run("add", "-A")
    run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "kit")
    run("config", "uploadpack.allowReachableSHA1InWant", "true")
    commit = run("rev-parse", "HEAD")
    index = json.loads(Path(tool.mod.os.environ["NOVA_ASSETS_INDEX"]).read_text())
    index["packs"].append({"id": "git-kit", "title": "Git Kit", "author": "Kenney-like", "licence": "CC0-1.0",
                           "licence_file": "README.md", "url": "https://example.invalid/kit", "git": f"file://{src}",
                           "commit": commit, "include": ["sounds/"], "root": "", "bytes": 9, "formats": ["ogg"],
                           "godot3": "ready: test", "kinds": ["audio"], "tags": ["jump"], "proven_in": []})
    Path(tool.mod.os.environ["NOVA_ASSETS_INDEX"]).write_text(json.dumps(index))
    code, res = tool("fetch", "git-kit")
    assert code == 0 and res["commit"] == commit and res["verified"] == "git commit", res
    code, res = tool("list", "git-kit")
    assert res["files"] == ["sounds/jump.ogg"]                     # code and .import files are not offered
    code, res = tool("import", "git-kit", "jump.ogg", "--to", "game/assets/audio", "--project", str(tool.proj))
    assert code == 0 and res["imported"] == ["game/assets/audio/jump.ogg"]
    led = json.loads((tool.proj / "assets.lock.json").read_text())
    assert led["files"][0]["commit"] == commit and led["files"][0]["archive_sha256"] is None
    assert f"commit `{commit}`" in (tool.proj / "CREDITS.md").read_text()
    code, res = tool("import", "git-kit", "scripts/player.gd", "--to", "game", "--project", str(tool.proj))
    assert code == 2 and "not in git-kit" in res["error"]
    index["packs"][-1]["commit"] = "0" * 40
    Path(tool.mod.os.environ["NOVA_ASSETS_INDEX"]).write_text(json.dumps(index))
    code, res = tool("fetch", "git-kit")
    assert code == 1 and "failed" in res["error"]
