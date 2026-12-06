"""NOVA Game Engine Registry for native Xbox games (docs/XBOX-ENGINES.md).

Static, reviewed knowledge lives in app/intelligence/engines.json (an identical copy in docs/intelligence/): engines,
pinned versions, licences, packaging facts, risks and per-capability evidence levels. This module adds live evidence
from NOVA's own Xbox builds (table xbox_builds): how many builds of each engine were packaged, launched by the relay,
and confirmed on hardware by the owner, with the toolchain versions those builds used.

Evidence only goes up with proof. A capability becomes hardware_verified only when a build of that engine was launched
and the owner confirmed it ran (app/xbox.py: confirm); a package or a Linux render never counts as hardware evidence.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

DATA = Path(__file__).parent / "intelligence" / "engines.json"
ORDER = ("unavailable", "engine_feature", "implemented", "build_verified", "hardware_verified")


def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def engine_of(facts: dict) -> str:
    b = (facts or {}).get("build") or {}
    return str(b.get("engine_id") or (b.get("engine") or {}).get("id") or "kit")


def evidence(db) -> dict:
    """Per engine: builds, packaged, launched and owner-confirmed builds, plus the latest toolchain seen."""
    out: dict = {}
    try:
        rows = db.all("SELECT id, created, version, stages, facts FROM xbox_builds ORDER BY id")
    except Exception:  # noqa: BLE001 — no Xbox table yet (the Xbox service creates it): no live evidence
        rows = []
    for r in rows:
        try:
            facts, stages = json.loads(r["facts"] or "{}"), json.loads(r["stages"] or "{}")
        except ValueError:
            continue
        e = out.setdefault(engine_of(facts), {"builds": 0, "packaged": 0, "launched": 0, "hardware_verified": 0,
                                              "last_build": None, "last_hardware_build": None, "toolchain": None})
        e["builds"] += 1
        done = lambda k: (stages.get(k) or {}).get("status") == "done"   # noqa: E731
        e["packaged"] += done("package_validated")
        e["launched"] += done("launched")
        if done("hardware_verified"):
            e["hardware_verified"] += 1
            e["last_hardware_build"] = {"id": r["id"], "version": r["version"], "at": stages["hardware_verified"].get("at")}
        e["last_build"] = {"id": r["id"], "version": r["version"], "at": r["created"]}
        b = facts.get("build") or {}
        e["toolchain"] = {"compiler": b.get("compiler", ""), "engine": (b.get("engine") or {}).get("editor", ""),
                          "dependencies": b.get("dependencies") or []}
    return out


def registry(db=None) -> dict:
    """The registry with live evidence merged in. Capabilities an engine provides (anything but unavailable /
    engine_feature) become hardware_verified once the owner confirmed a launched build of that engine."""
    data = load()
    ev = evidence(db) if db is not None else {}
    for eng in data["engines"]:
        e = ev.get(eng["id"]) or {"builds": 0, "packaged": 0, "launched": 0, "hardware_verified": 0,
                                  "last_build": None, "last_hardware_build": None, "toolchain": None}
        eng["evidence"] = e
        hw = e["hardware_verified"] > 0
        for cap in eng["capabilities"].values():
            if hw and cap["status"] in ("implemented", "build_verified"):
                cap["status"] = "hardware_verified"
        statuses = [c["status"] for c in eng["capabilities"].values()]
        eng["summary"] = {s: statuses.count(s) for s in ORDER if statuses.count(s)}
        eng["hardware_verified"] = hw
    return data


def prompt_summary(db=None) -> str:
    """A short section for Xbox requests: which engine to choose and what is proven (kept compact)."""
    data = registry(db)
    lines = ["Game engines NOVA can build for Xbox (choose by need; set \"engine\" in nova-xbox.json):"]
    for eng in data["engines"]:
        caps = eng["capabilities"]
        proven = [k for k, v in caps.items() if v["status"] in ("build_verified", "hardware_verified")]
        missing = [k for k, v in caps.items() if v["status"] == "unavailable"]
        hw = ("hardware-confirmed by the owner" if eng["hardware_verified"]
              else "not yet confirmed on the owner's Xbox")
        lines.append(f"- `{eng['id']}` {eng['name']} ({eng['licence']}): {eng['role']} Use when {eng['use_when']}. "
                     + (f"Start: `{eng['init']}`; it is built by GitHub Actions (docs/UNITY.md). " if eng.get("init") else
                        f"Template `{eng['template']}` (`nova-xbox init DIR --template {eng['template']}`). ") +
                     f"Proven by NOVA's build/tests: {', '.join(proven[:12]) or 'none'}"
                     + (f"; not available: {', '.join(missing)}" if missing else "") + f"; {hw}.")
    if any((e.get("live_runtime") or {}).get("mode") == "web_export" for e in data["engines"]):
        lines.append("Godot 3.6 and Unity games also get a browser build (Live Game: the owner plays it on a phone and sends feedback "
                     "with clips and game state as a revision). Keep it working there: WebGL 2, no GDNative-only paths (the "
                     "GDScript fallback runs), controller input through Input actions. Feedback evidence from the browser "
                     "build is not evidence about the console.")
    lines.append("Do not write your own engine or renderer. Heavy simulation code (e.g. a soft-body solver) goes in a "
                 "GDNative C library compiled by nova-xbox; keep a GDScript fallback and report which one ran.")
    if any(e["id"] == "unity6" for e in data["engines"]):
        lines.append("Unity (`unity6`, skill nova-unity-game): C# only, world built from code, Input System for the "
                     "controller, `nova-unity check` until ok. Unity never runs in your workspace: NOVA compiles, tests and "
                     "builds it on GitHub Actions after your run and sends you the compiler errors.")
    return "\n".join(lines)


def capability_names() -> list[str]:
    names: list[str] = []
    for eng in load()["engines"]:
        names += [k for k in eng["capabilities"] if k not in names]
    return names


def choose(text: str) -> Optional[str]:
    """Deterministic hint for a request: unity6 when it names Unity, godot3 when it needs anything the kit cannot do,
    else None (agent decides)."""
    low = (text or "").lower()
    if re.search(r"\bunity\b", low):
        return "unity6"
    needs = ("mesh", "model", "texture", "audio", "sound", "music", "physics", "vehicle", "car", "truck", "terrain",
             "animation", "skeletal", "gltf", "glb", "fbx", "obj", "soft-body", "soft body", "deform", "3d engine")
    return "godot3" if any(w in low for w in needs) else None
