"""NOVA Game Development Intelligence for native Xbox games (docs/GAMECRAFT.md).

Static, reviewed knowledge lives in app/intelligence/gamecraft.json (identical copy in docs/intelligence/):
- `patterns`: the gameplay implementation catalog (technique, how, how to verify, where it is proven);
- `lessons`: engine/platform pitfalls NOVA verified while building games.

Lessons are persistent memory through NOVA Knowledge (no parallel store): each one is seeded once as a "Known Issues"
record tagged `gamecraft` (Knowledge.ensure never overwrites the owner's edits), and any record the owner adds with the
tag `gamecraft` is retrieved the same way. For an Xbox request this module picks the matching patterns (keywords, no
model call) and the matching lessons (critical ones always, then full-text matches), and builds one compact prompt
section. Deterministic and cheap: no model call, a bounded number of characters.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

DATA = Path(__file__).parent / "intelligence" / "gamecraft.json"
SOURCE = "release:gamecraft-lesson:"
TAG = "gamecraft"
PROMPT_BUDGET = 6500


def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _hits(text: str, keywords: list) -> int:
    low = f" {(text or '').lower()} "
    return sum(1 for k in keywords if re.search(r"(?<![a-z0-9])" + re.escape(k.lower()) + r"(?:e?s)?(?![a-z0-9])", low))


def patterns_for(text: str, limit: int = 8) -> list[dict]:
    """Catalog entries whose keywords occur in the request, best first. Menus and playtest probes always apply."""
    scored = []
    for i, p in enumerate(load()["patterns"]):
        n = _hits(text, p["keywords"])
        if n or p["id"] in ("controller-menus", "playtest-probes"):
            scored.append((-n, i, p))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [p for _, _, p in scored[:limit]]


def seed(knowledge) -> int:
    """Insert each shipped lesson into Knowledge once (keyed by source). Returns how many lessons are shipped."""
    lessons = load()["lessons"]
    for les in lessons:
        knowledge.ensure(SOURCE + les["id"], {
            # "implemented", never "decided": decided records are added to every task's prompt (Knowledge.for_task),
            # and these only concern games; app/gamecraft.py adds them to Xbox requests itself.
            "namespace": "Known Issues", "status": "implemented",
            "title": les["title"], "tags": f"{TAG},{les['tags']}"[:300],
            "body": lesson_body(les), "paths": les.get("source") or "agent/skills/nova-gamecraft/"})
    return len(lessons)


VERIFIED_FIELDS = ("symptom", "root_cause", "wrong_assumption", "correct_pattern", "source", "regression_test", "engine",
                   "runtime_evidence")


def lesson_body(les: dict) -> str:
    """Knowledge text of a lesson. Verified playtest lessons (docs/GAME-FEEL.md) lead with what to do, then the verified
    cause and the rest of their eight fields; the prompt keeps the text before "Evidence:"."""
    if not les.get("verified"):
        return f"{les['body']}\nEvidence: {les['evidence']}"
    return (f"Do: {les['correct_pattern']}\nCause (verified): {les['root_cause']}\nSymptom: {les['symptom']}\n"
            f"Wrong assumption: {les['wrong_assumption']}\nReusable source: {les['source']}\n"
            f"Regression test: {les['regression_test']}\nEngine: {les['engine']}\nEvidence: {les['runtime_evidence']}")


def lessons_for(knowledge, text: str, limit: int = 6) -> list[dict]:
    """Lessons from Knowledge for this request: critical shipped ones first, then full-text matches among records
    tagged gamecraft (shipped or added by the owner)."""
    if knowledge is None:
        return []
    picked: dict[int, dict] = {}
    critical = {SOURCE + x["id"] for x in load()["lessons"] if x.get("critical")}
    rows = knowledge.db.all("SELECT * FROM knowledge WHERE tags LIKE ? ORDER BY id", (f"%{TAG}%",))
    for r in rows:
        if r["source"] in critical:
            picked[r["id"]] = r
    try:
        found = knowledge.search(text, project=None, limit=40, any_term=True)
    except Exception:  # noqa: BLE001 — a malformed full-text query must never block a task
        found = []
    for r in found:
        if len(picked) >= limit:
            break
        if TAG in (r.get("tags") or "").split(","):
            picked.setdefault(r["id"], r)
    return list(picked.values())[:max(limit, len(critical))]


def prompt_section(text: str, knowledge=None) -> str:
    """Compact guidance for an Xbox request: the nova-gamecraft workflow, matching catalog entries and lessons."""
    lines = ["NOVA gamecraft (Godot 3.6 games; load the `nova-gamecraft` skill for the library and the full workflow):",
             "- Assets: `nova-assets search WORDS` (curated CC0 packs, Godot notes and clip names) → "
             "`nova-assets import PACK FILE… --to game/assets/…` (writes assets.lock.json + CREDITS.md; NOVA checks them). "
             "CC0 first; never copy assets from elsewhere without a recorded licence.",
             "- Verify like NOVA does: `nova-xbox test`, then `nova-xbox playtest` with your own playtest/*.json "
             "scenarios (the game played with a virtual controller), then `nova-xbox build`.",
             "- Godot 3.6, not 4: `nova-xbox api show Class[.method]` and `nova-xbox api find WORD` give exact signatures "
             "from the pinned engine's ClassDB; `nova-xbox api check` flags Godot 4 names with the 3.6 replacement "
             "(`nova-xbox test` runs it first).",
             "- Running is not healthy: NOVA plays the browser build for a while (nova-webcheck) and recurring errors "
             "fail delivery; fix causes, never filter output."]
    from . import workflow
    if "nova-game-feel" in workflow.contextual_skills(text, "xbox_game"):
        lines.append("- Game feel & runtime integrity: load the `nova-game-feel` skill (lib/fps_motor.gd, lib/audio.gd, "
                     "lib/integrity_monitor.gd). Integrity before polish: floor contact, solids, camera, spawn/respawn, "
                     "pause; then controller feel, restrained damage feedback, an event-driven measured mix "
                     "(`nova-assets audio --write`). Prove it with runtime tests and a long scripted session.")
    cut = lambda t, n: t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + " …"   # noqa: E731
    pats = patterns_for(text, limit=7)
    if pats:
        lines.append("Gameplay catalog entries that match this request (proven techniques; the skill has the lib files):")
        for p in pats:
            lines.append(cut(f"- {p['title']}: {p['how']} Verify: {p['verify']}.", 380))
    les = lessons_for(knowledge, text)
    if les:
        lines.append("Lessons NOVA learned building games (Knowledge, editable by the owner):")
        for r in les:
            body = " ".join((r.get("body") or "").split("\nEvidence:")[0].split())
            lines.append(cut(f"- {r['title']}: {body}", 330))
    out, used = [], 0
    for ln in lines:
        if used + len(ln) > PROMPT_BUDGET:
            break
        out.append(ln)
        used += len(ln) + 1
    return "\n".join(out)


def catalog(knowledge=None) -> dict:
    """For the API/UI: catalog entries and the lessons as stored in Knowledge (owner edits included)."""
    data = load()
    stored = []
    if knowledge is not None:
        stored = knowledge.db.all("SELECT id, title, tags, status, source, updated FROM knowledge WHERE tags LIKE ? ORDER BY id",
                                  (f"%{TAG}%",))
    return {"patterns": data["patterns"], "lessons": data["lessons"], "knowledge": stored}


def lesson_ids() -> list[str]:
    return [x["id"] for x in load()["lessons"]]


def find(pid: str) -> Optional[dict]:
    return next((p for p in load()["patterns"] if p["id"] == pid), None)


# ── transfer evaluation (docs/GAMECRAFT.md, part C) ─────────────────────────────────────────────────────────────────
TOOL_RE = re.compile(r"\b(nova-xbox|nova-assets)\s+(?:--json\s+)?([a-z]+)")
WEIGHTS = {"xbox_playtest": 30, "xbox_tests": 15, "xbox_build": 5, "xbox_audit": 5, "xbox_package": 5, "visual": 15,
           "xbox_assets": 10, "used_assets": 5, "ran_playtest": 5, "delivery": 5}
# Scored separately (docs/GAME-FEEL.md) so earlier 100-point scorecards stay comparable.
FEEL_WEIGHTS = {"runtime_integrity": 10, "skill_game_feel": 4, "measured_audio": 3, "audio_check": 3}


def evaluate(agent, tid: int) -> dict:
    """Scorecard for one Xbox game task from NOVA's own records: the quality gate's checks, the commands and skills
    the agent used, tokens and cost. Facts only; hardware is never inferred (only the owner confirms it)."""
    t = agent.task(tid)
    if not t:
        return {"error": "not_found"}
    q = agent.quality_view(tid) or {}
    checks = {c["id"]: c for c in q.get("checks", [])}
    usage: dict = {"nova-xbox": {}, "nova-assets": {}}
    skills, tool_calls, commands = [], 0, 0
    for e in agent.events(tid, 0, 20000):
        if e["kind"] != "tool":
            continue
        tool_calls += 1
        d = e["data"]
        inp = d.get("input") if isinstance(d.get("input"), dict) else {}
        if d.get("tool") == "skill":
            name = str(inp.get("name") or d.get("title") or "")[:60]
            if name and name not in skills:
                skills.append(name)
        if d.get("tool") == "bash":
            commands += 1
            for tool, sub in TOOL_RE.findall(str(inp.get("command") or "")):
                usage[tool][sub] = usage[tool].get(sub, 0) + 1
    status = lambda cid: (checks.get(cid) or {}).get("status")   # noqa: E731
    visual = checks.get("xbox_visual") or {}
    earned = {
        "xbox_playtest": status("xbox_playtest") == "passed", "xbox_tests": status("xbox_tests") == "passed",
        "xbox_build": status("xbox_build") == "passed", "xbox_audit": status("xbox_audit") == "passed",
        "xbox_package": status("xbox_package") == "passed", "visual": visual.get("status") == "passed",
        "xbox_assets": status("xbox_assets") == "passed", "used_assets": bool(usage["nova-assets"].get("import")),
        "ran_playtest": bool(usage["nova-xbox"].get("playtest")), "delivery": q.get("delivery") == "verified"}
    feel = {"runtime_integrity": status("xbox_runtime_integrity") == "passed",
            "skill_game_feel": any("nova-game-feel" in s for s in skills),
            "measured_audio": bool(usage["nova-assets"].get("audio")),
            "audio_check": status("xbox_audio") in ("passed", "warning")}
    diag = agent.diagnostics(tid)
    return {
        "task": {"id": tid, "model": t.get("model"), "state": t.get("state"), "outcome": t.get("outcome"),
                 "repo": t.get("repo"), "delivery": q.get("delivery", "pending")},
        "score": sum(WEIGHTS[k] for k, v in earned.items() if v), "max_score": sum(WEIGHTS.values()), "earned": earned,
        "game_feel": {"score": sum(FEEL_WEIGHTS[k] for k, v in feel.items() if v), "max_score": sum(FEEL_WEIGHTS.values()),
                      "earned": feel, "note": "audio_check is a measurement, not a judgement of the mix"},
        "checks": {cid: {"status": c["status"], "detail": c.get("detail", "")} for cid, c in checks.items()},
        "tool_use": {"tool_calls": tool_calls, "shell_commands": commands, "nova-xbox": usage["nova-xbox"],
                     "nova-assets": usage["nova-assets"], "skills_loaded": skills},
        "usage": {"requests": diag["requests"], "input_tokens": diag["input_tokens"], "output_tokens": diag["output_tokens"],
                  "models": diag["models"], "cost_usd": q.get("cost_usd", 0.0),
                  "correction_rounds": q.get("attempts", 0)},
        "hardware": "not verified: only the owner confirms the game on the Xbox",
    }
