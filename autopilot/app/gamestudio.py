"""NOVA Game Studio (docs/GAME-STUDIO.md): the owner edits a Unity game visually, in the browser build of the game.

Where things run:
  * The game itself renders in the owner's browser (the project's WebGL build from GitHub Actions, served by Live Game).
    The Unity side (agent/unity/kit/Assets/Nova/Studio, excluded from Xbox builds) answers hierarchy / inspect / set /
    transform / spawn / delete commands sent through nova-live.js. No model call and no CI build per edit.
  * This controller keeps each project's working state (Assets/Resources/nova-studio.json, schema 1), an operation log
    with undo/redo, and versioned checkpoints committed to the project's branch on GitHub with conflict detection. The
    same file is applied by NovaStudioState in every build, the Xbox package included, so saved edits ship.
  * Protection: categories the owner locks (world geometry, visual direction, materials, characters, physics, camera,
    gameplay, UI) refuse live edits in that category and refuse agent change sets touching their paths (publish and CI).
  * AI requests are ordinary Service Desk tickets (type xbox) with the project's protection in the prompt; NOVA's
    verification pipeline judges them as for any Unity game.
  * Import: an existing repository is linked as it is; a public Unity repository (e.g. Boat Attack) is copied into a new
    private repository by a GitHub Actions job in that repository (upstream untouched, LFS art stored as plain files),
    adopted with `nova-unity adopt` on a skeleton (runner /tools/unity/adopt), on a `nova-studio` branch.
  * Builds reuse UnityCI (GitHub Actions) and app/xbox.py (Live Game, signing, the home relay).
  * Asset Library: a curated, licence-checked collection (app/intelligence/studio-assets.json) imported on demand by
    `nova-assets` in the agent workspace (runner /tools/assets/import): hashes, ledger and credits, FBX for Unity's own
    importer. An imported asset is placeable without AI after the next build.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

STATE_PATH = "Assets/Resources/nova-studio.json"
DEFS_PATH = "Assets/Resources/nova-studio-defs.json"
LIBRARY_DIR = "Assets/Resources/NovaLibrary"
SCHEMA_VERSION = 1
CATEGORIES = ("world", "visual", "materials", "character", "physics", "camera", "gameplay", "ui")
CATEGORY_LABELS = {"world": "World geometry", "visual": "Visual direction & lighting", "materials": "Materials & shaders",
                   "character": "Character appearance & animation", "physics": "Physics", "camera": "Camera",
                   "gameplay": "Gameplay code & tuning", "ui": "User interface"}
# Paths an agent may not change while a category is protected. Globs: ** any folders, * within one name.
DEFAULT_GLOBS = {
    "world": ["Assets/**/*.unity", "Assets/**/*.terrainlayer", "Assets/**/TerrainData*.asset", "Assets/**/Terrain*/**",
              "ProjectSettings/EditorBuildSettings.asset"],
    "visual": ["Assets/**/*.png", "Assets/**/*.jpg", "Assets/**/*.jpeg", "Assets/**/*.tga", "Assets/**/*.psd",
               "Assets/**/*.exr", "Assets/**/*.hdr", "Assets/**/*.tif", "Assets/**/*.lighting", "Assets/**/LightingData.asset",
               "Assets/**/*Volume*.asset", "Assets/**/*Pipeline*.asset", "Assets/**/*Renderer*.asset", "Assets/**/*.vfx",
               "ProjectSettings/GraphicsSettings.asset", "ProjectSettings/QualitySettings.asset"],
    "materials": ["Assets/**/*.mat", "Assets/**/*.shader", "Assets/**/*.shadergraph", "Assets/**/*.shadersubgraph",
                  "Assets/**/*.hlsl", "Assets/**/*.cginc", "Assets/**/*.compute"],
    "character": ["Assets/**/*.fbx", "Assets/**/*.blend", "Assets/**/*.anim", "Assets/**/*.controller",
                  "Assets/**/*.overrideController", "Assets/**/*.mask", "Assets/**/Character*/**", "Assets/**/Characters/**"],
    "physics": ["ProjectSettings/DynamicsManager.asset", "ProjectSettings/Physics2DSettings.asset",
                "ProjectSettings/TimeManager.asset", "Assets/**/*.physicMaterial", "Assets/**/*.physicsMaterial"],
    "camera": ["Assets/**/*Camera*.cs", "Assets/**/*Camera*.prefab", "Assets/**/*Cinemachine*/**"],
    "gameplay": ["Assets/**/*.cs"],
    "ui": ["Assets/**/*.uxml", "Assets/**/*.uss", "Assets/**/UI/**", "Assets/**/*Canvas*.prefab"],
}
ALWAYS_PROTECTED = [STATE_PATH]           # only Game Studio writes the owner's saved edits
ID_RE = re.compile(r"^[^\x00-\x1f]{1,400}$")
KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,120}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
REPO_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_OPS = 5000                            # per project; the oldest undone/applied entries beyond this are dropped
MAX_STATE_BYTES = 2 * 1024 * 1024
OP_KINDS = ("transform", "prop", "active", "spawn", "delete", "restore", "replace")
# Licences accepted for imported repositories (SPDX). The Unity Companion License is accepted for projects that run on
# Unity (Boat Attack); it is detected from the licence text.
OK_LICENCES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "Unlicense", "Zlib", "ISC", "MIT-0"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS gs_projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, repo TEXT NOT NULL, branch TEXT NOT NULL,
  engine TEXT NOT NULL DEFAULT 'unity6', origin TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL,
  base_revision INTEGER NOT NULL DEFAULT 0, remote_sha TEXT NOT NULL DEFAULT '', protection TEXT NOT NULL DEFAULT '{}',
  settings TEXT NOT NULL DEFAULT '{}', build_id INTEGER, created REAL NOT NULL, updated REAL NOT NULL,
  archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS gs_ops (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, op TEXT NOT NULL, before TEXT NOT NULL,
  after TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS gs_ops_project ON gs_ops(project_id, id);
CREATE TABLE IF NOT EXISTS gs_checkpoints (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, revision INTEGER NOT NULL, message TEXT NOT NULL,
  commit_sha TEXT NOT NULL DEFAULT '', blob_sha TEXT NOT NULL DEFAULT '', state TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS gs_checkpoints_project ON gs_checkpoints(project_id, id DESC);
CREATE TABLE IF NOT EXISTS gs_builds (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, target TEXT NOT NULL, status TEXT NOT NULL,
  commit_sha TEXT NOT NULL DEFAULT '', facts TEXT NOT NULL DEFAULT '{}', xbox_build_id INTEGER, created REAL NOT NULL,
  updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS gs_builds_project ON gs_builds(project_id, id DESC);
"""


class StudioError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, data: Optional[dict] = None):
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data or {}


def _loads(s: Any, default: Any) -> Any:
    try:
        return json.loads(s) if isinstance(s, str) and s else default
    except ValueError:
        return default


# ── the saved-state document (pure functions; the same rules as NovaStudioState.cs) ──────────────────────────────────
def empty_state() -> dict:
    return {"schema": SCHEMA_VERSION, "revision": 0, "objects": {}, "spawned": [], "deleted": []}


def canonical(state: dict) -> bytes:
    """The bytes committed to GitHub: sorted keys, so the same state always gives the same file (and blob sha)."""
    return (json.dumps(state, sort_keys=True, indent=1, ensure_ascii=False, allow_nan=False) + "\n").encode()


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def _num(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) or abs(float(v)) > 1e7:
        raise StudioError("invalid", "numbers must be finite and within ±10,000,000")
    return float(v)


def _vec(v: Any) -> list:
    if not isinstance(v, list) or len(v) != 3:
        raise StudioError("invalid", "a vector needs three numbers")
    return [_num(x) for x in v]


def _transform(t: Any) -> dict:
    if not isinstance(t, dict) or not t or set(t) - {"p", "r", "s"}:
        raise StudioError("invalid", "a transform has p (position), r (rotation) and/or s (scale)")
    return {k: _vec(t[k]) for k in ("p", "r", "s") if k in t}


def _value(v: Any) -> Any:
    """A property value: number, boolean, short text, or a list of 2–4 numbers (vectors, colours)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return _num(v)
    if isinstance(v, str):
        if len(v) > 200 or any(ord(c) < 32 for c in v):
            raise StudioError("invalid", "text values are at most 200 printable characters")
        return v
    if isinstance(v, list) and 2 <= len(v) <= 4:
        return [_num(x) for x in v]
    raise StudioError("invalid", "unsupported value (number, true/false, text, or 2–4 numbers)")


def _id(v: Any, what: str = "object id") -> str:
    if not isinstance(v, str) or not ID_RE.match(v):
        raise StudioError("invalid", f"a valid {what} is required")
    return v


def validate_state(s: Any) -> dict:
    """Normalise a state document (from the owner, a checkpoint or GitHub). Refuses newer schemas."""
    if not isinstance(s, dict):
        raise StudioError("invalid", "the saved state must be an object")
    schema = s.get("schema", SCHEMA_VERSION)
    if not isinstance(schema, int) or schema > SCHEMA_VERSION:
        raise StudioError("incompatible", f"this state was written by a newer Game Studio (schema {schema}); NOVA reads "
                                          f"schema {SCHEMA_VERSION}", 409)
    out = empty_state()
    rev = s.get("revision", 0)
    out["revision"] = int(rev) if isinstance(rev, (int, float)) and not isinstance(rev, bool) and rev >= 0 else 0
    for oid, e in (s.get("objects") or {}).items():
        _id(oid)
        if not isinstance(e, dict):
            raise StudioError("invalid", f"bad entry for {oid}")
        entry: dict = {}
        if "t" in e:
            entry["t"] = _transform(e["t"])
        if "active" in e:
            if not isinstance(e["active"], bool):
                raise StudioError("invalid", "active must be true or false")
            entry["active"] = e["active"]
        if e.get("props"):
            if not isinstance(e["props"], dict):
                raise StudioError("invalid", "props must be an object")
            entry["props"] = {}
            for k, v in e["props"].items():
                if not KEY_RE.match(str(k)):
                    raise StudioError("invalid", f"bad property name {k!r}")
                entry["props"][k] = _value(v)
        if entry:
            out["objects"][oid] = entry
    seen = set()
    for sp in s.get("spawned") or []:
        if not isinstance(sp, dict):
            raise StudioError("invalid", "spawned entries are objects")
        sid = _id(sp.get("id"))
        if not sid.startswith("studio:") or sid in seen:
            raise StudioError("invalid", "created objects need unique studio: ids")
        seen.add(sid)
        e = {"id": sid}
        if sp.get("asset"):
            e["asset"] = _id(sp["asset"], "asset key")
        elif sp.get("source"):
            e["source"] = _id(sp["source"], "source id")
        else:
            raise StudioError("invalid", f"{sid} needs an asset or a source object")
        for k in ("parent", "name"):
            if sp.get(k):
                e[k] = _id(sp[k], k)
        out["spawned"].append(e)
    for d in s.get("deleted") or []:
        did = _id(d)
        if did not in out["deleted"]:
            out["deleted"].append(did)
    if len(canonical(out)) > MAX_STATE_BYTES:
        raise StudioError("too_large", "the saved state is larger than 2 MB")
    return out


def validate_op(op: Any) -> dict:
    if not isinstance(op, dict) or op.get("kind") not in OP_KINDS:
        raise StudioError("invalid", f"an operation has a kind: {', '.join(OP_KINDS)}")
    k = op["kind"]
    out: dict = {"kind": k}
    cat = op.get("category") or ("world" if k in ("transform", "spawn", "delete", "restore", "active") else "")
    if k == "replace":
        out["state"] = validate_state(op.get("state"))
        out["label"] = str(op.get("label") or "replace")[:120]
        return out
    out["id"] = _id(op.get("id"))
    if cat:
        if cat not in CATEGORIES:
            raise StudioError("invalid", "unknown category")
        out["category"] = cat
    if k == "transform":
        out["value"] = _transform(op.get("value"))
        if op.get("previous") is not None:
            out["previous"] = _transform(op["previous"])
    elif k == "prop":
        if not KEY_RE.match(str(op.get("key") or "")):
            raise StudioError("invalid", "a property name is required")
        out["key"] = op["key"]
        out["value"] = _value(op.get("value"))
        if op.get("previous") is not None:
            out["previous"] = _value(op["previous"])
    elif k == "active":
        if not isinstance(op.get("value"), bool):
            raise StudioError("invalid", "active needs true or false")
        out["value"] = op["value"]
        out["previous"] = not op["value"] if not isinstance(op.get("previous"), bool) else op["previous"]
    elif k == "spawn":
        if not out["id"].startswith("studio:"):
            raise StudioError("invalid", "new objects need a studio: id")
        if op.get("asset"):
            out["asset"] = _id(op["asset"], "asset key")
        elif op.get("source"):
            out["source"] = _id(op["source"], "source id")
        else:
            raise StudioError("invalid", "spawn needs an approved asset or an object to copy")
        for x in ("parent", "name"):
            if op.get(x):
                out[x] = _id(op[x], x)
        if op.get("value") is not None:
            out["value"] = _transform(op["value"])
    return out


def part(state: dict, oid: str) -> dict:
    """Everything the state says about one object (what an operation can change)."""
    return {"object": copy.deepcopy(state["objects"].get(oid)), "deleted": oid in state["deleted"],
            "spawned": copy.deepcopy(next((s for s in state["spawned"] if s["id"] == oid), None))}


def set_part(state: dict, oid: str, p: dict) -> None:
    if p.get("object"):
        state["objects"][oid] = copy.deepcopy(p["object"])
    else:
        state["objects"].pop(oid, None)
    if p.get("deleted") and oid not in state["deleted"]:
        state["deleted"].append(oid)
    if not p.get("deleted") and oid in state["deleted"]:
        state["deleted"].remove(oid)
    idx = next((i for i, s in enumerate(state["spawned"]) if s["id"] == oid), None)
    if p.get("spawned"):
        if idx is None:
            state["spawned"].append(copy.deepcopy(p["spawned"]))
        else:
            state["spawned"][idx] = copy.deepcopy(p["spawned"])
    elif idx is not None:
        state["spawned"].pop(idx)


def apply_op(state: dict, op: dict) -> dict:
    """The new state after one validated operation (deterministic; the input is not changed)."""
    s = copy.deepcopy(state)
    k = op["kind"]
    if k == "replace":
        rev = s["revision"]
        s = copy.deepcopy(op["state"])
        s["revision"] = rev
        return s
    oid = op["id"]
    if k == "spawn":
        if any(x["id"] == oid for x in s["spawned"]):
            raise StudioError("exists", f"{oid} already exists", 409)
        e = {"id": oid, **{x: op[x] for x in ("asset", "source", "parent", "name") if x in op}}
        s["spawned"].append(e)
        if op.get("value"):
            s["objects"].setdefault(oid, {})["t"] = dict(op["value"])
        return s
    if k == "delete":
        if oid.startswith("studio:"):           # a created object is simply no longer created
            set_part(s, oid, {"object": None, "deleted": False, "spawned": None})
        elif oid not in s["deleted"]:
            s["deleted"].append(oid)
        return s
    if k == "restore":
        if oid in s["deleted"]:
            s["deleted"].remove(oid)
        return s
    e = s["objects"].setdefault(oid, {})
    if k == "transform":
        e["t"] = {**e.get("t", {}), **op["value"]}
    elif k == "active":
        e["active"] = op["value"]
    elif k == "prop":
        e.setdefault("props", {})[op["key"]] = op["value"]
    return s


def live_command(op: dict, undo: bool) -> Optional[list]:
    """What the open preview must do so the running game matches the state after an undo or redo (Game Studio's
    bridge commands). None: nothing to send; ["reload"]: reload the preview and push the whole state."""
    k = op["kind"]
    if k == "replace":
        return ["reload"]
    oid = op["id"]
    if k == "transform":
        v = op.get("previous") if undo else op["value"]
        return ["transform", oid, v] if v else None
    if k == "prop":
        v = op.get("previous") if undo else op["value"]
        return ["set", oid, op["key"], v] if v is not None else None
    if k == "active":
        return ["active", oid, op["previous"] if undo else op["value"]]
    if k == "spawn":
        if undo:
            return ["destroy", oid]
        return ["spawn", op["asset"], oid] if op.get("asset") else ["duplicate", op["source"], oid]
    if k == "delete":
        return ["restore", oid] if undo else ["delete", oid]
    if k == "restore":
        return ["delete", oid] if undo else ["restore", oid]
    return None


def _glob_re(g: str) -> re.Pattern:
    out, i = "", 0
    while i < len(g):
        if g.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif g.startswith("**", i):
            out += ".*"
            i += 2
        elif g[i] == "*":
            out += "[^/]*"
            i += 1
        elif g[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(g[i])
            i += 1
    return re.compile("^" + out + "$", re.IGNORECASE)


def protection_rules(protection: dict) -> list:
    """[(category, glob)] in force for a project's protection settings."""
    rules = [("game_studio", g) for g in ALWAYS_PROTECTED]
    for c in protection.get("categories") or []:
        if c in DEFAULT_GLOBS:
            rules += [(c, g) for g in DEFAULT_GLOBS[c]]
    rules += [("custom", g) for g in protection.get("paths") or []]
    return rules


def violations(protection: dict, paths: list) -> list:
    rules = [(c, g, _glob_re(g)) for c, g in protection_rules(protection)]
    out = []
    for p in paths:
        p = str(p).lstrip("./")
        for c, g, rx in rules:
            if rx.match(p):
                out.append({"path": p, "category": c, "rule": g})
                break
    return out


def _protection(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    cats = [c for c in raw.get("categories") or [] if c in CATEGORIES]
    paths = []
    for g in raw.get("paths") or []:
        g = str(g).strip()
        if not g or len(g) > 200 or g.startswith("/") or ".." in g.split("/"):
            raise StudioError("invalid", f"bad protected path pattern {g!r}")
        paths.append(g)
    return {"categories": sorted(set(cats), key=CATEGORIES.index), "paths": paths[:50]}


# ── the service ──────────────────────────────────────────────────────────────────────────────────────────────────────
class GameStudio:
    BUILD_WAIT_S = 90 * 60

    def __init__(self, ctrl, agent, tickets=None):
        self.ctrl, self.agent, self.db, self.tickets = ctrl, agent, ctrl.db, tickets
        self.db._c.executescript(SCHEMA)
        self._jobs: dict[str, asyncio.Task] = {}
        agent.studio_guard = self.guard
        agent.studio = self

    # projects
    def _row(self, pid: int) -> dict:
        r = self.db.one("SELECT * FROM gs_projects WHERE id=? AND archived=0", (pid,))
        if not r:
            raise StudioError("not_found", "no such Game Studio project", 404)
        return r

    def project(self, pid: int) -> dict:
        r = self._row(pid)
        state = _loads(r["state"], empty_state())
        ops = self.db.all("SELECT undone FROM gs_ops WHERE project_id=?", (pid,))
        latest = self.db.one("SELECT * FROM gs_builds WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,))
        return {"id": r["id"], "name": r["name"], "repo": r["repo"], "branch": r["branch"], "engine": r["engine"],
                "origin": _loads(r["origin"], {}), "state": state, "base_revision": r["base_revision"],
                "dirty": self._dirty(r), "protection": {"categories": [], "paths": [], **_loads(r["protection"], {})},
                "settings": _loads(r["settings"], {}), "build_id": r["build_id"], "created": r["created"],
                "updated": r["updated"], "can_undo": any(not o["undone"] for o in ops),
                "can_redo": any(o["undone"] for o in ops), "latest_build": self._build_public(latest) if latest else None,
                "categories": [{"key": c, "label": CATEGORY_LABELS[c], "paths": DEFAULT_GLOBS[c]} for c in CATEGORIES]}

    def _dirty(self, r: dict) -> bool:
        cp = self.db.one("SELECT state FROM gs_checkpoints WHERE project_id=? ORDER BY id DESC LIMIT 1", (r["id"],))
        saved = _loads(cp["state"], None) if cp else None
        cur = _loads(r["state"], empty_state())
        if saved is None:
            return bool(cur["objects"] or cur["spawned"] or cur["deleted"])
        return {**saved, "revision": 0} != {**cur, "revision": 0}

    def projects(self) -> list:
        return [{"id": r["id"], "name": r["name"], "repo": r["repo"], "branch": r["branch"], "updated": r["updated"],
                 "origin": _loads(r["origin"], {}), "build_id": r["build_id"]}
                for r in self.db.all("SELECT * FROM gs_projects WHERE archived=0 ORDER BY updated DESC")]

    def create(self, name: str, repo: str, branch: str, origin: Optional[dict] = None, state: Optional[dict] = None,
               remote_sha: str = "") -> dict:
        name = (name or "").strip()
        if not 1 <= len(name) <= 80:
            raise StudioError("invalid", "name the project (1–80 characters)")
        if not REPO_RE.match(repo or ""):
            raise StudioError("invalid", "the repository must be owner/name")
        if not BRANCH_RE.match(branch or ""):
            raise StudioError("invalid", "invalid branch name")
        st = validate_state(state) if state else empty_state()
        now = time.time()
        cur = self.db.x("INSERT INTO gs_projects(name,repo,branch,origin,state,base_revision,remote_sha,created,updated) "
                        "VALUES(?,?,?,?,?,?,?,?,?)", (name, repo, branch, json.dumps(origin or {}), json.dumps(st),
                                                      st["revision"], remote_sha, now, now))
        pid = cur.lastrowid
        if state:
            self.db.x("INSERT INTO gs_checkpoints(project_id,revision,message,blob_sha,state,created) VALUES(?,?,?,?,?,?)",
                      (pid, st["revision"], "loaded from GitHub", remote_sha, json.dumps(st), now))
        self.db.event("info", "studio", f"Game Studio project {name} created", repo=repo, branch=branch)
        return self.project(pid)

    def archive(self, pid: int) -> dict:
        self._row(pid)
        self.db.x("UPDATE gs_projects SET archived=1, updated=? WHERE id=?", (time.time(), pid))
        return {"ok": True}

    def set_protection(self, pid: int, raw: dict) -> dict:
        self._row(pid)
        self.db.x("UPDATE gs_projects SET protection=?, updated=? WHERE id=?", (json.dumps(_protection(raw)), time.time(), pid))
        self.db.event("info", "studio", "Game Studio protection changed", project=pid)
        return self.project(pid)

    def set_settings(self, pid: int, raw: dict) -> dict:
        r = self._row(pid)
        st = _loads(r["settings"], {})
        quality = raw.get("quality")
        if quality is not None:
            if quality not in ("low", "balanced", "high"):
                raise StudioError("invalid", "quality is low, balanced or high")
            st["quality"] = quality
        stream = raw.get("stream")
        if stream is not None:                 # Moonlight link to the owner's own PC (Sunshine); never public
            if not isinstance(stream, dict):
                raise StudioError("invalid", "stream settings must be an object")
            host = str(stream.get("host") or "").strip()
            if host and not re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9][A-Za-z0-9.-]{0,62}", host):
                raise StudioError("invalid", "the streaming PC is a LAN address or host name")
            st["stream"] = {"host": host, "app": str(stream.get("app") or "")[:80], "enabled": bool(stream.get("enabled"))}
        self.db.x("UPDATE gs_projects SET settings=?, updated=? WHERE id=?", (json.dumps(st), time.time(), pid))
        return self.project(pid)

    # operations, undo/redo
    def apply(self, pid: int, raw_op: dict) -> dict:
        r = self._row(pid)
        op = validate_op(raw_op)
        prot = _loads(r["protection"], {})
        if op.get("category") in (prot.get("categories") or []):
            raise StudioError("protected", f"{CATEGORY_LABELS[op['category']]} is protected in this project: unlock it in "
                                           "Game Studio → Protection to edit it", 423)
        state = _loads(r["state"], empty_state())
        new = apply_op(state, op)
        validate_state(new)
        before = part(state, op["id"]) if op["kind"] != "replace" else {"state": state}
        after = part(new, op["id"]) if op["kind"] != "replace" else {"state": new}
        now = time.time()
        self.db.x("DELETE FROM gs_ops WHERE project_id=? AND undone=1", (pid,))       # a new edit ends the redo branch
        self.db.x("INSERT INTO gs_ops(project_id,op,before,after,created) VALUES(?,?,?,?,?)",
                  (pid, json.dumps(op), json.dumps(before), json.dumps(after), now))
        self.db.x("UPDATE gs_projects SET state=?, updated=? WHERE id=?", (json.dumps(new), now, pid))
        n = self.db.one("SELECT COUNT(*) AS n FROM gs_ops WHERE project_id=?", (pid,))["n"]
        if n > MAX_OPS:
            self.db.x("DELETE FROM gs_ops WHERE id IN (SELECT id FROM gs_ops WHERE project_id=? ORDER BY id LIMIT ?)",
                      (pid, n - MAX_OPS))
        return {"op": op, "project": self.project(pid)}

    def _restore(self, pid: int, state: dict, which: dict, op: dict) -> dict:
        if op["kind"] == "replace":
            rev = state["revision"]
            state = copy.deepcopy(which["state"])
            state["revision"] = rev
        else:
            set_part(state, op["id"], which)
        return state

    def undo(self, pid: int) -> dict:
        r = self._row(pid)
        row = self.db.one("SELECT * FROM gs_ops WHERE project_id=? AND undone=0 ORDER BY id DESC LIMIT 1", (pid,))
        if not row:
            raise StudioError("nothing", "nothing to undo", 409)
        op = _loads(row["op"], {})
        state = self._restore(pid, _loads(r["state"], empty_state()), _loads(row["before"], {}), op)
        self.db.x("UPDATE gs_ops SET undone=1 WHERE id=?", (row["id"],))
        self.db.x("UPDATE gs_projects SET state=?, updated=? WHERE id=?", (json.dumps(state), time.time(), pid))
        return {"op": op, "live": live_command(op, True), "project": self.project(pid)}

    def redo(self, pid: int) -> dict:
        r = self._row(pid)
        row = self.db.one("SELECT * FROM gs_ops WHERE project_id=? AND undone=1 ORDER BY id LIMIT 1", (pid,))
        if not row:
            raise StudioError("nothing", "nothing to redo", 409)
        op = _loads(row["op"], {})
        state = self._restore(pid, _loads(r["state"], empty_state()), _loads(row["after"], {}), op)
        self.db.x("UPDATE gs_ops SET undone=0 WHERE id=?", (row["id"],))
        self.db.x("UPDATE gs_projects SET state=?, updated=? WHERE id=?", (json.dumps(state), time.time(), pid))
        return {"op": op, "live": live_command(op, False), "project": self.project(pid)}

    def history(self, pid: int, limit: int = 200) -> dict:
        self._row(pid)
        ops = [{"id": o["id"], "op": _loads(o["op"], {}), "undone": bool(o["undone"]), "created": o["created"]}
               for o in self.db.all("SELECT * FROM gs_ops WHERE project_id=? ORDER BY id DESC LIMIT ?", (pid, limit))]
        for o in ops:
            o["op"].pop("state", None)      # whole states are listed with checkpoints, not here
        cps = [{"id": c["id"], "revision": c["revision"], "message": c["message"], "commit": c["commit_sha"],
                "created": c["created"]}
               for c in self.db.all("SELECT * FROM gs_checkpoints WHERE project_id=? ORDER BY id DESC LIMIT 100", (pid,))]
        return {"ops": ops, "checkpoints": cps}

    # GitHub
    def _gh(self):
        from .agent import GitHub
        tok = self.agent.github_token()
        if not tok:
            raise StudioError("github_auth", "NOVA has no GitHub token (Settings → GitHub)", 400)
        return GitHub(tok, self.agent.github_transport, timeout=120)

    @staticmethod
    async def _remote_file(gh, repo: str, branch: str, path: str) -> tuple[Optional[str], Optional[bytes]]:
        from .agent import AgentError
        try:
            j = (await gh._req("GET", f"/repos/{repo}/contents/{path}", params={"ref": branch})).json()
        except AgentError as e:
            if e.code == "github_not_found":
                return None, None
            raise
        if not isinstance(j, dict) or j.get("type") != "file":
            return None, None
        if j.get("encoding") == "base64" and j.get("content") is not None:
            return j.get("sha"), base64.b64decode(j["content"])
        raw = await gh._req("GET", f"/repos/{repo}/git/blobs/{j['sha']}", headers={"accept": "application/vnd.github.raw"})
        return j.get("sha"), raw.content

    async def remote(self, pid: int) -> dict:
        """The state saved on GitHub (for conflict review): revision, blob sha, compatibility."""
        r = self._row(pid)
        gh = self._gh()
        try:
            sha, data = await self._remote_file(gh, r["repo"], r["branch"], STATE_PATH)
        finally:
            await gh.c.aclose()
        if sha is None:
            return {"exists": False, "conflict": False}
        try:
            st = validate_state(json.loads(data))
            compatible, why = True, ""
        except (ValueError, StudioError) as e:
            st, compatible, why = None, False, getattr(e, "message", str(e))
        return {"exists": True, "sha": sha, "revision": (st or {}).get("revision"), "compatible": compatible, "why": why,
                "conflict": bool(r["remote_sha"]) and sha != r["remote_sha"] or (not r["remote_sha"] and sha is not None),
                "state": st}

    async def save(self, pid: int, message: str = "", force: bool = False) -> dict:
        """Commit the working state as a new checkpoint (revision + 1) on the project's branch. Refused with 409 when
        the file on GitHub changed since NOVA last read or wrote it, unless the owner chose to overwrite it."""
        from .agent import AgentError
        r = self._row(pid)
        state = _loads(r["state"], empty_state())
        gh = self._gh()
        try:
            sha, data = await self._remote_file(gh, r["repo"], r["branch"], STATE_PATH)
            if sha is not None and sha != r["remote_sha"] and not force:
                remote_rev = None
                try:
                    remote_rev = json.loads(data).get("revision")
                except ValueError:
                    pass
                raise StudioError("conflict", "the saved edits on GitHub changed since Game Studio last saved them (another "
                                              "device or a commit). Review: keep yours (overwrite) or load the GitHub "
                                              "version.", 409, {"remote_sha": sha, "remote_revision": remote_rev})
            if sha is not None:
                try:
                    validate_state(json.loads(data))
                except StudioError as e:
                    if e.code == "incompatible" and not force:
                        raise
                except ValueError:
                    pass
            new_rev = max(int(r["base_revision"]), int(state.get("revision") or 0)) + 1
            state["revision"] = new_rev
            body = canonical(state)
            msg = (message or "").strip()[:200] or f"Game Studio: saved edits (revision {new_rev})"
            head = await gh.head_sha(r["repo"], r["branch"])
            commit = await gh._commit(r["repo"], head, [{"path": STATE_PATH, "content_b64": base64.b64encode(body).decode()}],
                                      msg + "\n\nWritten by NOVA Game Studio (docs/GAME-STUDIO.md).")
            try:
                await gh._req("PATCH", f"/repos/{r['repo']}/git/refs/heads/{r['branch']}", json={"sha": commit, "force": False})
            except AgentError as e:
                raise StudioError("conflict", f"{r['branch']} moved on GitHub while saving; try again ({e.message})", 409)
        finally:
            await gh.c.aclose()
        blob = git_blob_sha(body)
        now = time.time()
        self.db.x("UPDATE gs_projects SET state=?, base_revision=?, remote_sha=?, updated=? WHERE id=?",
                  (json.dumps(state), new_rev, blob, now, pid))
        self.db.x("INSERT INTO gs_checkpoints(project_id,revision,message,commit_sha,blob_sha,state,created) VALUES(?,?,?,?,?,?,?)",
                  (pid, new_rev, msg, commit, blob, json.dumps(state), now))
        self.db.event("info", "studio", f"Game Studio saved revision {new_rev}", project=pid, commit=commit)
        return {"revision": new_rev, "commit": commit, "project": self.project(pid)}

    async def pull(self, pid: int) -> dict:
        """Load the state saved on GitHub as the working state (an undoable replace)."""
        rem = await self.remote(pid)
        if not rem.get("exists"):
            raise StudioError("not_found", "there are no saved edits on GitHub yet", 404)
        if not rem.get("compatible"):
            raise StudioError("incompatible", rem.get("why") or "the saved edits cannot be read", 409)
        res = self.apply(pid, {"kind": "replace", "state": rem["state"], "label": f"loaded revision {rem['revision']} from GitHub"})
        self.db.x("UPDATE gs_projects SET remote_sha=?, base_revision=? WHERE id=?", (rem["sha"], rem["revision"] or 0, pid))
        return {**res, "live": ["reload"], "project": self.project(pid)}

    def restore_checkpoint(self, pid: int, cid: int) -> dict:
        c = self.db.one("SELECT * FROM gs_checkpoints WHERE id=? AND project_id=?", (cid, pid))
        if not c:
            raise StudioError("not_found", "no such checkpoint", 404)
        res = self.apply(pid, {"kind": "replace", "state": _loads(c["state"], empty_state()),
                               "label": f"restored revision {c['revision']}"})
        return {**res, "live": ["reload"]}

    # protection for agents
    def guard(self, tid: int, paths: list) -> None:
        """Called before an agent's change set is published or built: refuses paths the project protects."""
        from .agent import AgentError
        row = self.db.one("SELECT t.options FROM ticket_runs r JOIN tickets t ON t.id=r.ticket_id WHERE r.task_id=? "
                          "ORDER BY r.id DESC LIMIT 1", (tid,)) if self._has_tickets() else None
        pid = (_loads(row["options"], {}).get("studio") or {}).get("project_id") if row else None
        if not pid:
            return
        p = self.db.one("SELECT protection FROM gs_projects WHERE id=?", (pid,))
        if not p:
            return
        bad = violations(_loads(p["protection"], {}), paths)
        if bad:
            listed = ", ".join(f"{b['path']} ({CATEGORY_LABELS.get(b['category'], b['category'])})" for b in bad[:6])
            raise AgentError("protected", f"the change touches parts of the game the owner protected in Game Studio: {listed}"
                                          f"{' …' if len(bad) > 6 else ''}. Unlock them in Game Studio → Protection or ask "
                                          "for a change that leaves them alone.", 423, {"violations": bad[:50]})

    def _has_tickets(self) -> bool:
        return bool(self.db.one("SELECT name FROM sqlite_master WHERE type='table' AND name='ticket_runs'"))

    def request_prompt(self, pid: int, description: str) -> str:
        p = self.project(pid)
        prot = p["protection"]
        locked = [CATEGORY_LABELS[c] for c in prot.get("categories") or []]
        rules = [g for _, g in protection_rules(prot)]
        st = p["state"]
        return (description.strip() + "\n\n---\nNOVA Game Studio project “" + p["name"] + "” (Unity 6, branch " + p["branch"] + ").\n"
                "Protected parts (NOVA refuses to publish or build a change that touches them): "
                + (", ".join(locked) if locked else "none besides the saved edits") + ".\n"
                "Protected paths: " + ", ".join(rules[:40]) + ".\n"
                f"Never edit {STATE_PATH}: it holds the owner's saved visual edits (revision {st['revision']}, "
                f"{len(st['objects'])} objects changed, {len(st['spawned'])} created, {len(st['deleted'])} removed), applied "
                "at runtime in every build. Keep object names and hierarchy stable: the saved edits find objects by scene "
                "path (or a NovaId component). To make a new value editable in Game Studio, add [NovaTunable] to the field "
                f"or list it in {DEFS_PATH}."
                + (self.director.prompt_note(pid) if getattr(self, "director", None) else ""))

    async def request(self, pid: int, description: str, model: str = "") -> dict:
        if not self.tickets:
            raise StudioError("unavailable", "the Service Desk is not available", 503)
        p = self.project(pid)
        description = (description or "").strip()
        if not 5 <= len(description) <= 15000:
            raise StudioError("invalid", "describe the change (5–15000 characters)")
        body = {"title": f"{p['name']}: {description.splitlines()[0][:90]}", "type": "xbox", "repo": p["repo"],
                "base": p["branch"], "description": self.request_prompt(pid, description), "studio": {"project_id": pid}}
        if model:
            body["model"] = model
        t = await self.tickets.create(body)
        self.db.event("info", "studio", "Game Studio request sent to the Service Desk", project=pid, ticket=t.get("id"))
        return t

    def requests(self, pid: int) -> list:
        if not self._has_tickets():
            return []
        rows = self.db.all("SELECT id, title, status, updated, options FROM tickets ORDER BY id DESC LIMIT 200")
        return [{"id": r["id"], "title": r["title"], "status": r["status"], "updated": r["updated"]}
                for r in rows if (_loads(r["options"], {}).get("studio") or {}).get("project_id") == pid][:30]

    # editable definitions (members and approved assets)
    async def defs(self, pid: int) -> dict:
        r = self._row(pid)
        gh = self._gh()
        try:
            sha, data = await self._remote_file(gh, r["repo"], r["branch"], DEFS_PATH)
        finally:
            await gh.c.aclose()
        d = _loads(data.decode("utf-8", "replace") if data else "", {"schema": 1, "members": [], "assets": []})
        return {"sha": sha, "defs": d}

    @staticmethod
    def validate_defs(d: Any) -> dict:
        if not isinstance(d, dict):
            raise StudioError("invalid", "definitions must be an object")
        out = {"schema": 1, "members": [], "assets": []}
        for m in d.get("members") or []:
            if not isinstance(m, dict) or not re.fullmatch(r"[A-Za-z_][\w.]{0,150}", str(m.get("type") or "")) \
                    or not re.fullmatch(r"[A-Za-z_]\w{0,80}", str(m.get("member") or "")):
                raise StudioError("invalid", "each member needs a C# type (Namespace.Class) and a field or property name")
            e = {"type": m["type"], "member": m["member"], "category": m.get("category") or "gameplay"}
            if e["category"] not in CATEGORIES:
                raise StudioError("invalid", "unknown category")
            for k in ("min", "max", "step"):
                if m.get(k) is not None:
                    e[k] = _num(m[k])
            if m.get("label"):
                e["label"] = str(m["label"])[:80]
            out["members"].append(e)
        for a in d.get("assets") or []:
            if not isinstance(a, dict) or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,80}", str(a.get("key") or "")):
                raise StudioError("invalid", "each asset needs a key")
            e = {"key": a["key"], "label": str(a.get("label") or a["key"])[:80]}
            if a.get("resource"):
                if not re.fullmatch(r"[A-Za-z0-9][\w./ -]{0,200}", str(a["resource"])) or ".." in str(a["resource"]):
                    raise StudioError("invalid", "an asset's resource is a path inside a Resources folder")
                e["resource"] = a["resource"]
            elif a.get("source"):
                e["source"] = _id(a["source"], "source object")
            else:
                raise StudioError("invalid", "an asset needs a resource path or a scene object to copy")
            for k in ("category", "licence", "author", "page", "thumbnail", "library_id"):
                if a.get(k):
                    e[k] = str(a[k])[:300]
            out["assets"].append(e)
        if len(out["members"]) > 500 or len(out["assets"]) > 2000:
            raise StudioError("too_large", "too many definitions")
        return out

    async def save_defs(self, pid: int, raw: dict, extra_files: Optional[list] = None, message: str = "") -> dict:
        r = self._row(pid)
        d = self.validate_defs(raw)
        files = [{"path": DEFS_PATH, "content_b64": base64.b64encode(
            (json.dumps(d, indent=2, ensure_ascii=False) + "\n").encode()).decode()}] + list(extra_files or [])
        gh = self._gh()
        try:
            head = await gh.head_sha(r["repo"], r["branch"])
            commit = await gh._commit(r["repo"], head, files, (message or "Game Studio: editable definitions") +
                                      "\n\nWritten by NOVA Game Studio (docs/GAME-STUDIO.md).")
            await gh._req("PATCH", f"/repos/{r['repo']}/git/refs/heads/{r['branch']}", json={"sha": commit, "force": False})
        finally:
            await gh.c.aclose()
        self.db.x("UPDATE gs_projects SET updated=? WHERE id=?", (time.time(), pid))
        return {"commit": commit, "defs": d, "needs_build": True}

    # import
    async def link(self, name: str, repo: str, branch: str) -> dict:
        """An existing Unity repository NOVA can push to: checked, then opened with the edits saved on that branch."""
        gh = self._gh()
        try:
            acc = await gh.repo_access(repo, branch)
            if not acc.get("can_push"):
                raise StudioError("forbidden", "NOVA's GitHub token cannot push to this repository", 403)
            repo = acc["canonical"]
            branch = branch or acc["default_branch"]
            vsha, version = await self._remote_file(gh, repo, branch, "ProjectSettings/ProjectVersion.txt")
            if vsha is None:
                raise StudioError("not_unity", "this branch is not a Unity project (no ProjectSettings/ProjectVersion.txt)", 422)
            wsha, _ = await self._remote_file(gh, repo, branch, ".github/workflows/nova-unity.yml")
            ssha, sdata = await self._remote_file(gh, repo, branch, STATE_PATH)
        finally:
            await gh.c.aclose()
        state = None
        if ssha:
            try:
                state = validate_state(json.loads(sdata))
            except (ValueError, StudioError) as e:
                raise StudioError("incompatible", f"the saved edits on this branch cannot be read: {getattr(e, 'message', e)}", 409)
        m = re.search(r"m_EditorVersion:\s*(\S+)", version.decode("utf-8", "replace"))
        origin = {"kind": "linked", "editor": m.group(1) if m else "", "adopted": bool(wsha)}
        p = self.create(name, repo, branch, origin, state, ssha or "")
        if not wsha:
            p["next"] = ("This project is not adopted by NOVA yet (no nova-unity workflow). Send the request “Adopt this Unity "
                         "project with nova-unity adopt; keep every scene, prefab, material and GUID” from Game Studio.")
        return p

    async def import_public(self, name: str, url: str, ref: str, repo_name: str, game: str = "") -> dict:
        """Copy a public Unity repository into a new private repository in the token owner's account and adopt it.
        Step 1 (here): licence check, private repository, adoption overlay, import workflow. Step 2 runs in GitHub
        Actions in the new repository (it downloads upstream with its LFS art; upstream is only read). Step 3
        (`finish_import`) adds NOVA's workflow on the nova-studio branch."""
        m = re.fullmatch(r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?", (url or "").strip())
        if not m:
            raise StudioError("invalid", "give a public GitHub repository URL (https://github.com/owner/name)")
        upstream = f"{m.group(1)}/{m.group(2)}"
        if not NAME_RE.match(repo_name or ""):
            raise StudioError("invalid", "the new repository name may use letters, digits, . _ -")
        game = re.sub(r"[^A-Za-z0-9]", "", game or repo_name)[:31] or "Game"
        if not game[0].isalpha():
            game = "Game" + game[:27]
        gh = self._gh()
        try:
            info = (await gh._req("GET", f"/repos/{upstream}")).json()
            if info.get("private"):
                raise StudioError("invalid", "only public repositories can be imported this way; link your own instead")
            ref = (ref or "").strip() or info.get("default_branch") or "main"
            sha = (await gh._req("GET", f"/repos/{upstream}/commits/{ref}")).json()["sha"]
            licence = await self._licence(gh, upstream, sha)
            if not licence["ok"]:
                raise StudioError("licence", f"the licence of {upstream} could not be confirmed as reusable "
                                             f"({licence['name'] or 'none found'}): import refused", 422, licence)
            skeleton = {}
            for rel in ("ProjectSettings/ProjectVersion.txt", "Packages/manifest.json", ".gitignore"):
                _, data = await self._remote_file(gh, upstream, sha, rel)
                if data is not None:
                    skeleton[rel] = data.decode("utf-8", "replace")
            if "ProjectSettings/ProjectVersion.txt" not in skeleton:
                raise StudioError("not_unity", f"{upstream}@{ref} is not a Unity project at its root", 422)
            overlay = await self._adopt_overlay(game, skeleton)
            created = await gh.create_repo(repo_name, private=True, description=f"{name} — imported from {upstream} by NOVA Game Studio")
            repo = created["name"]
            files = [{"path": ".github/workflows/nova-import.yml",
                      "content_b64": base64.b64encode(import_workflow(upstream, sha).encode()).decode()}]
            for f in overlay["files"]:
                if not f["path"].startswith(".github/"):
                    files.append({"path": ".nova/import/overlay/" + f["path"], "content_b64": f["content_b64"]})
            wf = next((f for f in overlay["files"] if f["path"] == ".github/workflows/nova-unity.yml"), None)
            head = await gh.head_sha(repo, created["default_branch"])
            commit = await gh._commit(repo, head, files, f"NOVA Game Studio: import {upstream}@{sha[:12]}\n\nThe import "
                                      "workflow copies the upstream project (unchanged) and NOVA's adoption overlay.")
            await gh._req("PATCH", f"/repos/{repo}/git/refs/heads/{created['default_branch']}", json={"sha": commit})
        finally:
            await gh.c.aclose()
        origin = {"kind": "imported", "upstream": upstream, "ref": ref, "sha": sha, "licence": licence,
                  "status": "importing", "import_commit": commit, "editor": overlay.get("editor"),
                  "upgraded_from": overlay.get("upgraded_from"), "workflow_b64": wf["content_b64"] if wf else ""}
        p = self.create(name, repo, "nova-studio", origin)
        return p

    async def _licence(self, gh, repo: str, sha: str) -> dict:
        from .agent import AgentError
        try:
            j = (await gh._req("GET", f"/repos/{repo}/license", params={"ref": sha})).json()
        except AgentError:
            return {"ok": False, "name": "", "spdx": "", "path": ""}
        spdx = ((j.get("license") or {}).get("spdx_id") or "").strip()
        text = base64.b64decode(j.get("content") or "").decode("utf-8", "replace") if j.get("encoding") == "base64" else ""
        unity = "Unity Companion License" in text
        name = "Unity Companion License (for Unity-dependent projects)" if unity else ((j.get("license") or {}).get("name") or spdx)
        return {"ok": spdx in OK_LICENCES or unity, "name": name, "spdx": spdx, "path": j.get("path") or "",
                "sha": j.get("sha") or "", "note": ("Assets may be used only in projects that run on Unity; this game is "
                                                    "built with Unity.") if unity else ""}

    async def _adopt_overlay(self, game: str, skeleton: dict) -> dict:
        try:
            r = await self.agent._runner("POST", "/tools/unity/adopt", json={"name": game, "files": skeleton,
                                                                             "upgrade_editor": True}, timeout=180)
        except Exception as e:  # noqa: BLE001
            raise StudioError("runner", "the agent workspace could not prepare the adoption (is it installed and idle?): "
                                        f"{getattr(e, 'message', e)}", 503)
        j = r.json()
        if not j.get("ok"):
            raise StudioError("adopt", j.get("error") or "nova-unity adopt failed", 422)
        return j

    async def finish_import(self, pid: int) -> dict:
        """When the import job has pushed nova-import/result: put NOVA's workflow on top as branch nova-studio."""
        from .agent import AgentError
        r = self._row(pid)
        origin = _loads(r["origin"], {})
        if origin.get("kind") != "imported" or origin.get("status") == "ready":
            return self.project(pid)
        gh = self._gh()
        try:
            try:
                result = await gh.head_sha(r["repo"], "nova-import/result")
            except AgentError:
                runs = (await gh._req("GET", f"/repos/{r['repo']}/actions/runs", params={"per_page": 5})).json()
                last = next((x for x in runs.get("workflow_runs", []) if x.get("name") == "nova-import"), None)
                origin["import_run"] = {"status": (last or {}).get("status"), "conclusion": (last or {}).get("conclusion"),
                                        "url": (last or {}).get("html_url")}
                if last and last.get("conclusion") == "failure":
                    origin["status"] = "failed"
                self.db.x("UPDATE gs_projects SET origin=?, updated=? WHERE id=?", (json.dumps(origin), time.time(), pid))
                return self.project(pid)
            files = [{"path": ".github/workflows/nova-unity.yml", "content_b64": origin.get("workflow_b64") or ""}]
            commit = await gh._commit(r["repo"], result, files, "NOVA: Unity build workflow (nova-unity adopt)")
            try:
                await gh._req("POST", f"/repos/{r['repo']}/git/refs", json={"ref": "refs/heads/nova-studio", "sha": commit})
            except AgentError:
                await gh._req("PATCH", f"/repos/{r['repo']}/git/refs/heads/nova-studio", json={"sha": commit, "force": False})
            await gh._req("PATCH", f"/repos/{r['repo']}", json={"default_branch": "nova-studio"})
        finally:
            await gh.c.aclose()
        origin.update(status="ready", ready_commit=commit)
        origin.pop("workflow_b64", None)
        self.db.x("UPDATE gs_projects SET origin=?, updated=? WHERE id=?", (json.dumps(origin), time.time(), pid))
        self.db.event("info", "studio", "Game Studio import finished", project=pid, repo=r["repo"])
        return self.project(pid)

    # builds
    def _build_public(self, b: dict) -> dict:
        return {"id": b["id"], "target": b["target"], "status": b["status"], "commit": b["commit_sha"],
                "facts": _loads(b["facts"], {}), "xbox_build_id": b["xbox_build_id"], "created": b["created"],
                "updated": b["updated"]}

    def builds(self, pid: int) -> list:
        self._row(pid)
        return [self._build_public(b) for b in self.db.all("SELECT * FROM gs_builds WHERE project_id=? ORDER BY id DESC LIMIT 30", (pid,))]

    async def cancel_build(self, pid: int) -> dict:
        """Stop the project's running builds: NOVA stops waiting and asks GitHub to cancel the workflow runs of the
        project's CI branches (cancelling spends nothing; a finished run is left alone)."""
        from .agent import GitHub
        r = self._row(pid)
        running = self.db.all("SELECT * FROM gs_builds WHERE project_id=? AND status='running'", (pid,))
        if not running:
            raise StudioError("nothing", "no build is running for this project", 409)
        cancelled = []
        gh = GitHub(self.agent.github_token(), self.agent.github_transport, timeout=60) if self.agent.github_token() else None
        try:
            for b in running:
                job = self._jobs.pop(f"{pid}:{b['target']}", None)
                if job and not job.done():
                    job.cancel()
                if gh:
                    branch = f"nova-ci/{'xbox' if b['target'] == 'xbox' else 'web'}/studio-{pid}-{b['target']}"
                    runs = (await gh._req("GET", f"/repos/{r['repo']}/actions/runs",
                                          params={"branch": branch, "per_page": 5})).json().get("workflow_runs", [])
                    for run in runs:
                        if run.get("status") in ("queued", "in_progress", "waiting", "pending", "requested"):
                            await gh._req("POST", f"/repos/{r['repo']}/actions/runs/{run['id']}/cancel")
                            cancelled.append(run["id"])
                self.db.x("UPDATE gs_builds SET status='cancelled', facts=?, updated=? WHERE id=?",
                          (json.dumps({"cancelled": True, "runs": cancelled}), time.time(), b["id"]))
        finally:
            if gh:
                await gh.c.aclose()
        self.db.event("info", "studio", f"owner cancelled {len(running)} build(s)", project=pid)
        return {"cancelled": len(running), "runs": cancelled, "builds": self.builds(pid)}

    def start_build(self, pid: int, target: str) -> dict:
        r = self._row(pid)
        if target not in ("web", "xbox"):
            raise StudioError("invalid", "build target is web (preview) or xbox (package)")
        if _loads(r["origin"], {}).get("status") in ("importing", "failed"):
            raise StudioError("not_ready", "the project is still being imported", 409)
        key = f"{pid}:{target}"
        if key in self._jobs and not self._jobs[key].done():
            raise StudioError("busy", "this build is already running", 409)
        now = time.time()
        bid = self.db.x("INSERT INTO gs_builds(project_id,target,status,created,updated) VALUES(?,?,?,?,?)",
                        (pid, target, "running", now, now)).lastrowid
        self._jobs[key] = asyncio.ensure_future(self._build(pid, bid, target))
        return self._build_public(self.db.one("SELECT * FROM gs_builds WHERE id=?", (bid,)))

    async def _build(self, pid: int, bid: int, target: str) -> None:
        r = self._row(pid)
        status, facts, xbid = "failed", {}, None
        try:
            if target == "web" and r["build_id"]:
                reuse = await self._state_only_since_last_web(pid, r)
                if reuse:
                    self.db.x("UPDATE gs_builds SET status=?, facts=?, xbox_build_id=?, commit_sha=?, updated=? WHERE id=?",
                              ("done", json.dumps(reuse["facts"]), r["build_id"], reuse["commit"], time.time(), bid))
                    return
            ci = await self.agent.unity.run_ref(r["repo"], r["branch"], target, self.BUILD_WAIT_S * (2 if target == "xbox" else 1),
                                                f"studio-{pid}-{target}")
            web_zip, uwp = ci.pop("web_zip", None), ci.pop("uwp", None)
            facts = {"ci": ci}
            if ci.get("ran") and ci.get("conclusion") == "success" or web_zip or (uwp or {}).get("ok"):
                ufacts = (uwp or {}).get("facts") or {}
                xf = {"ran": True, "project": ".", "studio": {"project_id": pid, "build": bid},
                      "tests": ci.get("tests") or {"ran": False},
                      "ci": {"url": ci.get("url"), "commit": ci.get("commit"), "conclusion": ci.get("conclusion"), "mode": target},
                      "build": {"ok": None if target == "web" else bool((uwp or {}).get("ok")),
                                "stage": "ci_web" if target == "web" else "package", "engine_id": "unity6",
                                "identity": ufacts.get("identity") or f"Nova.Studio{pid}", "name": ufacts.get("name") or r["name"],
                                "version": ufacts.get("version") or "", "package_sha256": (uwp or {}).get("sha256", ""),
                                "error": (uwp or {}).get("error", "") if target == "xbox" else ""}}
                if web_zip:
                    xf["web"] = {"ok": True, "ran": True, "source": {"commit": ci.get("commit", ""), "dirty": False},
                                 "engine_version": "Unity", "note": "Game Studio preview build"}
                if (uwp or {}).get("ok"):
                    xf["package"] = uwp["name"]
                xb = await self.agent.xbox.ingest(0, bid, xf, sources={"web": web_zip, "package": (uwp or {}).get("path")})
                xbid = (xb or {}).get("id")
                status = "done" if ci.get("conclusion") == "success" else "failed"
            else:
                facts["reason"] = ci.get("reason") or "the build did not finish"
        except Exception as e:  # noqa: BLE001 — recorded on the build
            facts["error"] = f"{e.__class__.__name__}: {getattr(e, 'message', str(e))[:300]}"
        self.db.x("UPDATE gs_builds SET status=?, facts=?, xbox_build_id=?, commit_sha=?, updated=? WHERE id=?",
                  (status, json.dumps(facts), xbid, (facts.get("ci") or {}).get("commit", ""), time.time(), bid))
        if xbid and target == "web" and status == "done":
            self.db.x("UPDATE gs_projects SET build_id=? WHERE id=?", (xbid, pid))

    async def _state_only_since_last_web(self, pid: int, r: dict) -> Optional[dict]:
        """CI efficiency: when the only change since the last successful browser build is the saved edits file, that
        build is reused (the preview applies the saved state at runtime): no GitHub Actions minutes, no waiting. Xbox
        builds always run, because the package must carry the edits."""
        last = self.db.one("SELECT commit_sha FROM gs_builds WHERE project_id=? AND target='web' AND status='done' "
                           "AND commit_sha!='' ORDER BY id DESC LIMIT 1", (pid,))
        if not last:
            return None
        gh = self._gh()
        try:
            head = await gh.head_sha(r["repo"], r["branch"])
            if head == last["commit_sha"]:
                files: list = []
            else:
                cmp = (await gh._req("GET", f"/repos/{r['repo']}/compare/{last['commit_sha']}...{head}")).json()
                files = [f.get("filename") for f in cmp.get("files") or []]
                if not files or len(files) >= 300 or any(f != STATE_PATH for f in files):
                    return None
        except Exception:  # noqa: BLE001 — when in doubt, build
            return None
        finally:
            await gh.c.aclose()
        return {"commit": head, "facts": {"reused": True, "ci": {"commit": head, "conclusion": "success"},
                                          "reason": "only saved Game Studio edits changed since the last browser build: "
                                                    "it was reused (the preview applies them); no GitHub minutes used"}}

    # Asset Library
    @staticmethod
    def collection() -> dict:
        p = Path(__file__).resolve().parent / "intelligence" / "studio-assets.json"
        return json.loads(p.read_text(encoding="utf-8"))

    async def add_asset(self, pid: int, item_id: str) -> dict:
        """Import one curated asset into the project: nova-assets (agent workspace) downloads only that asset, verifies
        its hash and licence, and returns the files plus the project's updated ledger and credits; NOVA commits them and
        registers the asset in nova-studio-defs.json so it can be placed without AI after the next build."""
        col = self.collection()
        item = next((i for i in col["items"] if i["id"] == item_id), None)
        if not item:
            raise StudioError("not_found", "that asset is not in the Game Studio collection", 404)
        r = self._row(pid)
        gh = self._gh()
        try:
            ledger_sha, ledger = await self._remote_file(gh, r["repo"], r["branch"], "assets.lock.json")
            _, credits = await self._remote_file(gh, r["repo"], r["branch"], "CREDITS.md")
            _, defs_raw = await self._remote_file(gh, r["repo"], r["branch"], DEFS_PATH)
        finally:
            await gh.c.aclose()
        key = re.sub(r"[^A-Za-z0-9_-]", "_", item["id"])[:60]
        req = {"id": item["source_id"], "members": item.get("members") or [], "to": f"{LIBRARY_DIR}/{key}", "as": item.get("as") or "",
               "ledger": (ledger or b"").decode("utf-8", "replace"), "credits": (credits or b"").decode("utf-8", "replace")}
        try:
            res = (await self.agent._runner("POST", "/tools/assets/import", json=req, timeout=600)).json()
        except Exception as e:  # noqa: BLE001
            raise StudioError("runner", f"the agent workspace could not import the asset: {getattr(e, 'message', e)}", 503)
        if not res.get("ok"):
            raise StudioError("import", res.get("error") or "nova-assets refused the asset", 422)
        model = res.get("model") or ""
        defs = _loads((defs_raw or b"").decode("utf-8", "replace"), {"schema": 1, "members": [], "assets": []})
        defs["assets"] = [a for a in defs.get("assets") or [] if a.get("key") != key]
        resource = re.sub(r"\.[A-Za-z0-9]+$", "", model[len("Assets/Resources/"):]) if model.startswith("Assets/Resources/") else ""
        if not resource:
            raise StudioError("import", "the imported asset has no model file Unity can instantiate", 422)
        defs["assets"].append({"key": key, "label": item["title"], "resource": resource, "category": item.get("category", "world"),
                               "licence": item["licence"], "author": item.get("author", ""), "page": item.get("page", ""),
                               "thumbnail": item.get("thumbnail", ""), "library_id": item["id"]})
        out = await self.save_defs(pid, defs, res.get("files") or [], f"Game Studio: add {item['title']} ({item['licence']})")
        return {**out, "asset": key, "files": [f["path"] for f in res.get("files") or []], "bytes": res.get("bytes")}


def import_workflow(upstream: str, sha: str) -> str:
    """The one-time import job committed to the new private repository (runs on GitHub's machines, free minutes)."""
    return f"""# NOVA Game Studio import (docs/GAME-STUDIO.md). Runs once in this repository: copies {upstream} at
# {sha} (the original repository is only read), stores its Git LFS files as regular files (each is under GitHub's
# 100 MB limit, so no LFS quota is used), drops the original's own workflows, adds NOVA's adoption overlay
# (.nova/import/overlay) and pushes the result to the branch nova-import/result. NOVA then adds its Unity build
# workflow on the branch nova-studio. Safe to delete afterwards.
name: nova-import
on:
  push:
    paths: [".github/workflows/nova-import.yml"]
  workflow_dispatch:
permissions:
  contents: write
jobs:
  import:
    runs-on: ubuntu-24.04
    timeout-minutes: 60
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          path: nova
      - name: Copy {upstream} at the pinned commit
        run: |
          set -euo pipefail
          git init -q src && cd src
          git remote add origin https://github.com/{upstream}.git
          git fetch -q --depth 1 origin {sha}
          git checkout -q FETCH_HEAD
          git lfs install --local > /dev/null && git lfs pull
          cd .. && mkdir out && cd src
          git ls-files -z | xargs -0 -I{{}} cp --parents "{{}}" ../out/
          cd ../out
          rm -rf .github
          if [ -f .gitattributes ]; then grep -v 'filter=lfs' .gitattributes > .gitattributes.n || true; mv .gitattributes.n .gitattributes; fi
          cp -R ../nova/.nova/import/overlay/. .
          big=$(find . -type f -size +95M | head -5); if [ -n "$big" ]; then echo "::error::files over GitHub's limit: $big"; exit 1; fi
          git init -q -b result && git config user.name nova-import && git config user.email nova-import@users.noreply.github.com
          git add -A && git commit -qm "Imported {upstream}@{sha[:12]} unchanged (LFS files stored as regular files) + NOVA adoption overlay"
          git push -q "https://x-access-token:${{{{ github.token }}}}@github.com/${{GITHUB_REPOSITORY}}.git" result:refs/heads/nova-import/result
          du -sh . --exclude=.git
"""


# ── API ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
class CreateBody(BaseModel):
    mode: str = "link"                    # link | import
    name: str
    repo: str = ""
    branch: str = ""
    url: str = ""
    ref: str = ""
    repo_name: str = ""
    game: str = ""


class OpBody(BaseModel):
    op: dict


class SaveBody(BaseModel):
    message: str = ""
    force: bool = False


class DictBody(BaseModel):
    data: dict


class RequestBody(BaseModel):
    description: str
    model: str = ""


class BuildBody(BaseModel):
    target: str = "web"


class AssetBody(BaseModel):
    id: str


def register(app: FastAPI, ctrl, agent, tickets, admin, admin_write) -> GameStudio:
    svc = GameStudio(ctrl, agent, tickets)
    from .agent import AgentError

    def err(e: Exception) -> JSONResponse:
        if isinstance(e, StudioError):
            return JSONResponse(status_code=e.status, content={"error": e.code, "message": e.message, **e.data})
        if isinstance(e, AgentError):
            return JSONResponse(status_code=e.status, content={"error": e.code, "message": e.message})
        raise e

    async def call(f, *a, **k):
        try:
            res = f(*a, **k)
            return await res if asyncio.iscoroutine(res) else res
        except (StudioError, AgentError) as e:
            return err(e)

    P = "/autopilot/api/studio"

    @app.get(P + "/projects", dependencies=[Depends(admin)])
    async def studio_projects():
        return {"projects": svc.projects(), "categories": [{"key": c, "label": CATEGORY_LABELS[c]} for c in CATEGORIES]}

    @app.post(P + "/projects", dependencies=[Depends(admin_write)])
    async def studio_create(body: CreateBody):
        if body.mode == "import":
            return await call(svc.import_public, body.name, body.url, body.ref, body.repo_name, body.game)
        return await call(svc.link, body.name, body.repo, body.branch)

    @app.get(P + "/projects/{pid}", dependencies=[Depends(admin)])
    async def studio_project(pid: int):
        return await call(svc.project, pid)

    @app.delete(P + "/projects/{pid}", dependencies=[Depends(admin_write)])
    async def studio_archive(pid: int):
        return await call(svc.archive, pid)

    @app.post(P + "/projects/{pid}/ops", dependencies=[Depends(admin_write)])
    async def studio_op(pid: int, body: OpBody):
        return await call(svc.apply, pid, body.op)

    @app.post(P + "/projects/{pid}/undo", dependencies=[Depends(admin_write)])
    async def studio_undo(pid: int):
        return await call(svc.undo, pid)

    @app.post(P + "/projects/{pid}/redo", dependencies=[Depends(admin_write)])
    async def studio_redo(pid: int):
        return await call(svc.redo, pid)

    @app.get(P + "/projects/{pid}/history", dependencies=[Depends(admin)])
    async def studio_history(pid: int):
        return await call(svc.history, pid)

    @app.post(P + "/projects/{pid}/save", dependencies=[Depends(admin_write)])
    async def studio_save(pid: int, body: SaveBody):
        return await call(svc.save, pid, body.message, body.force)

    @app.get(P + "/projects/{pid}/remote", dependencies=[Depends(admin)])
    async def studio_remote(pid: int):
        return await call(svc.remote, pid)

    @app.post(P + "/projects/{pid}/pull", dependencies=[Depends(admin_write)])
    async def studio_pull(pid: int):
        return await call(svc.pull, pid)

    @app.post(P + "/projects/{pid}/checkpoints/{cid}/restore", dependencies=[Depends(admin_write)])
    async def studio_restore(pid: int, cid: int):
        return await call(svc.restore_checkpoint, pid, cid)

    @app.put(P + "/projects/{pid}/protection", dependencies=[Depends(admin_write)])
    async def studio_protection(pid: int, body: DictBody):
        return await call(svc.set_protection, pid, body.data)

    @app.put(P + "/projects/{pid}/settings", dependencies=[Depends(admin_write)])
    async def studio_settings(pid: int, body: DictBody):
        return await call(svc.set_settings, pid, body.data)

    @app.get(P + "/projects/{pid}/defs", dependencies=[Depends(admin)])
    async def studio_defs(pid: int):
        return await call(svc.defs, pid)

    @app.put(P + "/projects/{pid}/defs", dependencies=[Depends(admin_write)])
    async def studio_defs_save(pid: int, body: DictBody):
        return await call(svc.save_defs, pid, body.data)

    @app.post(P + "/projects/{pid}/requests", dependencies=[Depends(admin_write)])
    async def studio_request(pid: int, body: RequestBody):
        return await call(svc.request, pid, body.description, body.model)

    @app.get(P + "/projects/{pid}/requests", dependencies=[Depends(admin)])
    async def studio_requests(pid: int):
        return await call(svc.requests, pid)

    @app.post(P + "/projects/{pid}/import/finish", dependencies=[Depends(admin_write)])
    async def studio_finish_import(pid: int):
        return await call(svc.finish_import, pid)

    @app.get(P + "/projects/{pid}/builds", dependencies=[Depends(admin)])
    async def studio_builds(pid: int):
        return await call(svc.builds, pid)

    @app.post(P + "/projects/{pid}/builds", dependencies=[Depends(admin_write)])
    async def studio_build(pid: int, body: BuildBody):
        return await call(svc.start_build, pid, body.target)

    @app.get(P + "/library", dependencies=[Depends(admin)])
    async def studio_library():
        return svc.collection()

    # 128 px thumbnails generated once from each pack's own previews (static/studio-thumbs, ~40 KB in total): the page
    # never loads images from third-party hosts (the dashboard's CSP allows 'self' only).
    thumbs = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "studio-thumbs"))

    @app.get(P + "/library/thumbs/{name}", dependencies=[Depends(admin)])
    async def studio_thumb(name: str):
        if not re.fullmatch(r"[a-z0-9-]{1,120}\.jpg", name):
            raise HTTPException(404, "not found")
        target = os.path.join(thumbs, name)
        if not os.path.isfile(target):
            raise HTTPException(404, "not found")
        return FileResponse(target, media_type="image/jpeg",
                            headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})

    @app.post(P + "/projects/{pid}/library", dependencies=[Depends(admin_write)])
    async def studio_add_asset(pid: int, body: AssetBody):
        return await call(svc.add_asset, pid, body.id)

    @app.post(P + "/projects/{pid}/builds/cancel", dependencies=[Depends(admin_write)])
    async def studio_cancel_builds(pid: int):
        return await call(svc.cancel_build, pid)

    from . import devhost      # native development host on the owner's PC (relay + Unity CLI Loop)
    devhost.register(app, svc, admin, admin_write, call)
    return svc
