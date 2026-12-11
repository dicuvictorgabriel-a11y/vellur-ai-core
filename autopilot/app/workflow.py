"""NOVA workflow & design intelligence: classify a request and choose the agent's stages and skills.

Deterministic (no model call, ~1 ms). Data lives in app/intelligence/workflow.json and skills-registry.json
(docs/intelligence/). The result does three things:
- adds one compact "How to work" section to the agent's first prompt (stages, the skills to load, NOVA's run rules);
- tells the runner which native OpenCode skills to expose for this task (the others are not even listed);
- marks visual work, so NOVA's quality gate also runs the design detector (Impeccable) on the changed files.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from typing import Optional

from . import quality as qa

DATA = Path(__file__).resolve().parent / "intelligence"
STAGE_ORDER = ("understand", "classify", "research", "design", "plan", "prepare", "implement", "verify", "refine",
               "deliver", "learn")
# Labels of tickets.TYPES as they appear in NOVA's own prompt line "Request NOVA-12 · <label>. <brief>"
# (tickets imports agent, so the map is repeated here; tests/test_workflow.py keeps both equal).
TYPE_LABELS = {
    "Software development": "development", "Bug fix": "bug", "Feature": "feature", "UI / UX design": "design",
    "Research": "research", "Infrastructure": "infrastructure", "3D modelling": "3d",
    "Creative production": "creative", "General assistance": "general", "Application analysis": "analysis",
    "Xbox game": "xbox",
}
GENERIC_TYPES = {"development", "feature", "general", "design"}     # decided by the text, not the type
VISUAL_TYPES = {"design", "creative", "3d"}
NON_VISUAL_CLASSES = {"research", "analysis", "xbox_game"}   # xbox: native, no web page to check
GAMEPLAY = re.compile(r"\b(?:games?|gameplay|platformer|racing|shooter|joc(?:uri)?|FPS|TPS)\b", re.I)
GAME_CONTROLS = re.compile(
    r"\b(?:on[- ]foot|third[- ]person|first[- ]person|camera joystick|camera swipe|boat steering|"
    r"vehicle steering|reverse steering|mobile controls|control(?:e|uri) mobile|"
    r"joystick (?:inversion|inverted|direction|steering)|(?:inverted|horizontal) joystick)\b", re.I)
GAME_MOTION = re.compile(r"\b(?:movement|camera|steering|drive|driving|vehicles?|boats?|joystick|swipe)\b", re.I)
TYPE_LINE = re.compile(r"^\s*Request NOVA-\d+ · ([^.\n]+)\.", re.M)


@functools.lru_cache(maxsize=1)
def load() -> dict:
    return json.loads((DATA / "workflow.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=1)
def registry() -> dict:
    return json.loads((DATA / "skills-registry.json").read_text(encoding="utf-8"))


def _kw(word: str) -> re.Pattern:
    w = re.escape(word.lower())
    return re.compile(("\\b" if word[:1].isalnum() else "") + w + ("\\b" if word[-1:].isalnum() else ""))


def ticket_type(prompt: str) -> str:
    m = TYPE_LINE.search(prompt or "")
    return TYPE_LABELS.get(m.group(1).strip(), "") if m else ""


def _text(prompt: str) -> tuple[str, str]:
    """(description, description + criteria), without NOVA's own profile line."""
    parts = qa._sections(prompt)
    body = "\n".join(parts["request"]).strip()
    return body, "\n".join([body] + parts["acceptance"] + parts["expected"]).strip()


def classify(prompt: str, criteria: int = 0, design: bool = True, ttype: Optional[str] = None, spec: Optional[dict] = None) -> dict:
    """The workflow for one request: {class, title, visual, scope, large, stages, conditional, skills, guidance}."""
    wf = spec if spec is not None else load()
    classes = {c["id"]: c for c in wf["classes"]}
    ttype = ttype if ttype is not None else ticket_type(prompt)
    body, text = _text(prompt)
    low = " " + re.sub(r"\s+", " ", text.lower()) + " "
    chosen, reason = None, ""
    if ttype and ttype not in GENERIC_TYPES:
        chosen = next((c for c in wf["classes"] if ttype in c["match"].get("ticket_types", [])), None)
        reason = f"ticket type {ttype}" if chosen else ""
    if chosen is None:
        for c in wf["classes"]:
            m = c["match"]
            if m.get("max_chars") and len(body) > m["max_chars"]:
                continue
            # `ignore`: phrases that do not count (a web game "with Xbox controller support" is not a console game);
            # `unless`: words that rule the class out (owner report 2026-12-08: FREEDOM, a Three.js game, got the
            # native Xbox gate and no browser check because it mentioned an Xbox controller)
            seen = low
            for phrase in m.get("ignore", []):
                seen = _kw(phrase).sub(" ", seen)
            if any(_kw(k).search(low) for k in m.get("unless", [])):
                continue
            hit = next((k for k in m.get("keywords", []) if _kw(k).search(seen)), None)
            if hit:
                chosen, reason = c, f"keyword “{hit.strip()}”"
                break
    if chosen is None:
        chosen, reason = classes[wf["default_class"]], "default"
    large = len(text) > 1500 or criteria > 6
    visual = bool(design and chosen["id"] not in NON_VISUAL_CLASSES and
                  (ttype in VISUAL_TYPES or chosen.get("visual") or qa.NEEDS["browser"].search(text)))
    godot = (chosen["id"] not in NON_VISUAL_CLASSES | {"infrastructure", "creative"}
             and re.search(r"\bgodot(?:\s*4(?:\.\d+)*)?\b", text, re.I)
             and not re.search(r"\bgodot\s*3(?:\.\d+)?\b|(?:instead of|without|avoid|do not use|don't use|no) godot\b", text, re.I))
    godot_target = ("web" if re.search(r"\b(?:web|browser|webgl2?|safari|navigat(?:or|orul))\b", text, re.I)
                    else "native") if godot else ""
    full = visual and (chosen["id"] in ("new_app", "redesign", "visual_3d") or large)
    skills = list(chosen["skills"]) + contextual_skills(text, chosen["id"])
    gameplay = chosen["id"] not in {"infrastructure", "research", "analysis"} and bool(
        GAME_CONTROLS.search(text) or GAMEPLAY.search(text)
    ) and (chosen["id"] != "xbox_game" or bool(re.search(r"\b(?:mobile|touch|phone|telefon)\b", text, re.I)))
    if gameplay:
        skills.extend(["nova-operability", "nova-game-visual"])
    if chosen["id"] == "xbox_game" and "nova-game-visual" not in skills:
        skills.append("nova-game-visual")
    gameplay_motion = gameplay and bool(GAME_CONTROLS.search(text) or GAME_MOTION.search(text))
    stages = set(chosen["stages"])
    mods = wf["modifiers"]
    if large and chosen["id"] not in NON_VISUAL_CLASSES:
        skills += mods["large"]["skills"]
        stages.update(mods["large"]["stages_add"])
    if visual:
        mod = mods["visual"]["full" if full else "small"]
        skills = mod["skills"] + skills
        stages.update(mod["stages_add"])
    if chosen["id"] in ("visual_3d", "redesign"):
        skills = [s for s in skills if s != "test-driven-development"]
    conditional = {k: v for k, v in chosen.get("conditional", {}).items() if k not in stages}
    if not visual:
        stages.discard("design")
        conditional.pop("design", None)
    op = operability(chosen["id"], low, visual, full)
    if op is not None and gameplay:
        op["gameplay"] = True
        op["gameplay_inputs"] = bool(re.search(r"\b(?:3d|third.person|first.person|camera|boats?|vehicles?)\b", text, re.I))
        if (re.search(r"\b(?:weather|storm|day.?night|time.of.day|nightfall|vreme|furtun[ăa])\b", text, re.I)
                and (chosen["id"] != "bugfix" or re.search(r"visibility|lighting|dark|exposure|readab|vizibil|lumina", text, re.I))):
            op["visual_states"] = True
    if gameplay_motion and op and op["viewport"]:
        op["touch"] = True
    port = qa.source_port(text)
    three_defaults = (not port and gameplay and chosen["id"] in ("new_app", "visual_3d") and op and op["viewport"]
                      and bool(re.search(r"\b3d\b", text, re.I))
                      and not re.search(r"\b(?:unity|godot|babylon(?:\.js)?|playcanvas|unreal|webgpu|phaser|pixi(?:\.js)?|raw webgl)\b", text, re.I))
    explicit_three = bool(re.search(r"\bthree(?:\.js|js)\b", text, re.I)) and not re.search(
        r"(?:instead of|without|avoid|do not use|don't use|no) three(?:\.js|js)\b", text, re.I)
    three = bool((three_defaults or explicit_three and visual and chosen["id"] != "infrastructure")
                 and not re.search(r"(?:instead of|without|avoid|do not use|don't use|no) three(?:\.js|js)\b", text, re.I))
    if godot:
        skills.extend(["nova-godot4", "nova-game-visual", "nova-operability"])
        three = False
        if godot_target == "web":
            op = {**(op or {}), "godot4": "web", "gameplay": gameplay}
            skills.append("playwright-cli")
        else:
            mobile_target = bool(re.search(r"\b(?:mobile|touch|android|ios|phone)\b", text, re.I))
            gameplay_motion = gameplay_motion and mobile_target
            op = {"godot4": "native", **({"gameplay": True} if gameplay else {})}
            skills = [skill for skill in skills if skill not in ("playwright-cli", "frontend-design")]
    if three and op:
        op["three_diagnostics"] = True
    if three and "nova-game-visual" not in skills:
        skills.append("nova-game-visual")
    return {"class": chosen["id"], "title": chosen["title"], "reason": reason, "ticket_type": ttype,
            "visual": visual, "scope": ("full" if full else "small") if visual else "", "large": large,
            "stages": [s for s in STAGE_ORDER if s in stages], "conditional": conditional,
            "skills": list(dict.fromkeys(skills)), "guidance": chosen["guidance"],
            "gameplay_controls": gameplay,
            "gameplay_motion": gameplay_motion,
            "three_reference": three, "source_port": port,
            "operability": op,
            "presentation": presentation(chosen["id"], skills, low)}


def presentation(cls: str, skills: list, low: str) -> bool:
    """A Unity game whose request creates a game or is about its look gets NOVA's presentation standard (real imported
    models, no greybox; owner decision 2026-12-07) unless the request asks for a prototype or blockout."""
    if cls != "xbox_game" or "nova-unity-game" not in skills:
        return False
    up = load().get("unity_presentation") or {}
    if any(_kw(k).search(low) for k in up.get("exempt_keywords", [])):
        return False
    return any(_kw(k).search(low) for k in up.get("look_keywords", []))


def contextual_skills(text: str, cls: str) -> list[str]:
    """Skills a class adds only when the request is about what they cover (workflow.json `contextual_skills`), e.g.
    nova-game-feel for Xbox games with movement, cameras, combat, vehicles or sound — not for a quiz or a menu demo."""
    c = next((c for c in load()["classes"] if c["id"] == cls), None)
    low = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    hit = lambda words: any(_kw(k).search(low) for k in words)
    # `requires`: also needs one of these words (e.g. Unity-only skills); `unless`: never with these (Godot-only ones)
    return [x["skill"] for x in (c or {}).get("contextual_skills", [])
            if hit(x["keywords"]) and (not x.get("requires") or hit(x["requires"])) and not hit(x.get("unless") or [])]


def operability(cls: str, low: str, visual: bool, full: bool) -> Optional[dict]:
    """Which device checks NOVA's browser verification runs (docs/intelligence/OPERABILITY.md); None if not visual.

    Every visual task gets the control scan on desktop and phone. Viewport apps (3D, editors, canvases, maps) also
    get the primary-workspace check; significant ones (scope full) add orientation and touch gestures and the
    complete viewport matrix. Infrastructure work is verified on the project's own preview (for NOVA itself, the
    dashboard), which is not a viewport app: a word like "3D" or "canvas" in such a request must not force
    workspace/orientation/touch checks a dashboard cannot satisfy. A real 3D/editor/canvas deliverable is
    classified visual_3d, new_app, redesign or feature."""
    if not visual:
        return None
    op = load()["operability"]
    hit = next((k for k in op["viewport_keywords"] if _kw(k).search(low)), None)
    viewport = cls == "visual_3d" or (bool(hit) and cls != "infrastructure")
    return {"matrix": "full" if full else "baseline", "viewport": viewport, "workspace": viewport,
            "orientation": viewport and full, "touch": viewport and full,
            **({"infrastructure": True} if cls == "infrastructure" else {}),
            "reason": ("3D task" if cls == "visual_3d" else f"keyword “{hit}”") if viewport else ""}


def operability_criteria(w: dict) -> list[dict]:
    """Acceptance criteria NOVA adds by itself to significant new visual applications (mandatory, owner-visible)."""
    gameplay_test = "xbox_tests" if w.get("class") == "xbox_game" else "tests"
    mobile = [{"text": "Apply the mobile gameplay control standard to the affected controls. "
                       "Run focused tests for signed world movement, concurrent inputs and pointer recovery.",
               "needs": ["input_integrity", gameplay_test]}] if w.get("gameplay_motion") else []
    if w.get("class") == "xbox_game":    # console games: menus must work with the controller alone (2026-12-05)
        out = [dict(c) for c in load().get("xbox_criteria", [])]
        if w.get("presentation"):        # Unity games are never delivered as a greybox (2026-12-07)
            out += [dict(c, source="presentation") for c in load()["unity_presentation"]["criteria"]]
        return out + mobile
    op = w.get("operability")
    if (op or {}).get("godot4") == "native":
        return mobile
    if not op or w.get("scope") != "full" or w.get("class") not in ("new_app", "visual_3d", "redesign"):
        return mobile
    data = load()["operability"]
    return [dict(c) for c in data["criteria"] + (data["viewport_criteria"] if op.get("viewport") else [])] + mobile


RUN_RULES = ("Run rules: nobody answers questions during the run — where a skill says to ask your human partner, the "
             "user or the client, write the assumption in your report and continue. If three fixes for the same "
             "problem fail, stop and report STATUS: BLOCKED with the open question. Plans go to `.nova/plan.md` and you "
             "carry them out yourself in this session (no subagents, no separate review step). Reuse before writing: "
             "project code, then mature open-source libraries and platform APIs, then deterministic tools.")


def prompt_section(w: dict) -> str:
    """The section added to the first prompt (kept short: measured in docs/intelligence/BENCHMARKS.md)."""
    tags = ", ".join(x for x in (w["title"], "visual interface" if w["visual"] else "", "large" if w["large"] else "") if x)
    lines = [f"\n\n## NOVA workflow for this task ({tags})",
             "Stages, all in this one session: " + " → ".join(w["stages"]) + "." +
             ("" if not w["conditional"] else " Only when needed: " +
              "; ".join(f"{k} ({v})" for k, v in w["conditional"].items()) + "."),
             w["guidance"]]
    if w["skills"]:
        lines.append("Skills chosen for this task (load each with the skill tool when you reach its step): " +
                     ", ".join(f"`{s}`" for s in w["skills"]) + ".")
    if w.get("source_port"):
        lines.append("Open the supplied source and prove one original behavior with its original resources first. "
                     "Preserve the source engine and transforms unless the owner requires a change. "
                     "Report a missing essential input as BLOCKED before layout or polish.")
    godot = (w.get("operability") or {}).get("godot4")
    if godot == "web":
        lines.append("Godot Web: prove the first playable export with `nova-godot4 preview` and open $VELLUR_PREVIEW_URL. "
                     "Confirm the renderer and export preset first, then test in-game controls.")
    elif godot:
        lines.append("Godot native: prove the main scene and one interaction using the Godot editor. "
                     "Use the requested native renderer and confirm the export target.")
    if w.get("three_reference"):
        lines.append("For a new 3D browser game without an engine choice, start with Three.js. Preserve the existing "
                     "stack and explicit engine choices. In nova-game-visual, consult the Three.js reference for the component you need.")
    if w.get("gameplay_controls") and (godot != "native" or w.get("gameplay_motion")):
        lines.append("Mobile gameplay is a default: apply the Mobile gameplay section of `nova-operability` "
                     "where movement or vehicles exist. Exercise actual world directions, stationary swipe look, "
                     "simultaneous inputs and pointer recovery with the project's existing tests and NOVA preview.")
    if w["visual"] and godot != "native":
        lines.append("Preview the first working interaction early. Design: follow the project's DESIGN.md if it exists; "
                     + ("capture and compare the working port first. " if w.get("source_port") else "for new work or a redesign write PRODUCT.md and DESIGN.md first (see `nova-design`). "
                        if w["scope"] == "full" else "keep the change consistent with the existing interface. ")
                     + "NOVA runs a design detector on the changed files after your run.")
        op = w.get("operability") or {}
        lines.append("Operability: every visible control must really work (no dead buttons or fake success) on "
                     "desktop and on a phone in portrait with touch"
                     + ("; check the usable workspace in its active state in portrait and landscape" if op.get("viewport") else "")
                     + ". NOVA activates each control after your run; declare key outcomes in `.nova/controls.json` "
                     "(see `nova-operability`).")
    lines.append(RUN_RULES)
    lines.append("Report reusable verified facts with evidence. Update existing project guidance only when its rules change.")
    return "\n".join(lines)


def skill_ids() -> list[str]:
    return [s["id"] for s in registry()["skills"]]
