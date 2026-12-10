"""NOVA quality gate: a checklist from the request, trusted verification facts, a judged delivery state.

Design (docs/QUALITY.md):
- The checklist is extracted deterministically from the request NOVA already has (description, acceptance criteria,
  expected output, revision feedback). No extra model call.
- The facts come from the runner (`POST /tasks/{id}/verify`), i.e. NOVA's own code run after the agent's process
  ended: changed files, syntax checks, the project's declared tests, a real browser on the preview (WebGL2, blank
  canvases, page errors, mobile overflow, buttons, axe-core), the agent's recorded todo list and the files it cited.
- `judge` turns the facts into a delivery state. The agent's report can only *point* at evidence (citations); a claim
  without evidence, or contradicted by a failed check, never becomes "verified".
"""
from __future__ import annotations

import re
from typing import Optional

MAX_CRITERIA = 25
WEB_FILE = re.compile(r"\.(html?|m?js|cjs|tsx?|jsx|css|scss|vue|svelte|glsl|vert|frag|wgsl)$", re.I)
NEEDS = {
    "browser": re.compile(r"\b(browser|web ?page|website|web ?app|site|ui|interface|render(s|ed|ing)?|visual|webgl2?|canvas|"
                          r"three\.js|screen|layout|responsive|mobile|css|html|button|click|animation|game|dashboard|"
                          r"preview|screenshot|pagin[aă]|interfa[tț][aă])(s|es)?\b", re.I),
    "webgl": re.compile(r"\b(webgl2?|three\.js|shaders?|glsl|canvas(es)?|3d render(ing)?)\b", re.I),
    "responsive": re.compile(r"\b(responsive|mobile|phone|tablet|viewport|telefon)\b", re.I),
    "interaction": re.compile(r"\b(buttons?|click(s|ing)?|toggles?|switch(es)? (modes?|between)|interactive|forms?|butoane|buton)\b", re.I),
}
OPTIONAL = re.compile(r"\b(optional(ly)?|nice[- ]to[- ]have|if possible|bonus|op[tț]ional)\b", re.I)
# Positive owner directives, scoped to a clause. A mention in a question or an optional reference
# is not a request to port a product. Keep the owner's literal paths (including underscores).
PORT = re.compile(r"\b(?:port(?:ing|eaz[ăa])?|migrate|translate|transpile|convert)\b.{0,160}?"
                  r"\b(?:source(?:[ -]code)?|codul surs[ăa]|original (?:game|implementation)|codebase)\b|"
                  r"\b(?:source[ -](?:based )?port|portare din surs[ăa])\b", re.I)
INPUT = re.compile(r"\b(?:attach(?:ed|ment[s]?)|uploaded|ata[șs]at[ăaei]?)\b", re.I)
PRIORITY = re.compile(r"\b(?:must|required|mandatory|never|obligatoriu|trebuie)\b|"
                      r"^(?:use|preserve|do not (?:replace|substitute)|keep using|folose[șs]te)\b", re.I)
PREFERENCE = re.compile(r"^(?:prefer(?:red|ably|ence)?|i prefer|ideally|ar fi de preferat)\b", re.I)
DELEGATED = re.compile(r"^(?:your (?:choice|decision)|you (?:may choose|decide)|at your discretion|alege tu)\b", re.I)


def owner_clauses(text: str):
    for line in text.splitlines():
        if line.startswith("Request NOVA-"):
            continue
        for clause in re.split(r"(?<=[.!?;])\s+(?=[A-ZĂÎȘȚa-z])", line):
            yield re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", clause).strip()


def attachment_required(text: str) -> bool:
    return any(INPUT.search(c) and not (OPTIONAL.search(c) or CONDITIONAL.match(c) or PREFERENCE.match(c)
               or c.endswith("?") or re.search(r"\b(?:ignore|without|no attachments?|do not use|don't use)\b", c, re.I))
               for c in owner_clauses(text))


def source_port(text: str) -> bool:
    return any(PORT.search(c) and not c.endswith("?") and not
               (OPTIONAL.search(c) or CONDITIONAL.match(c) or PREFERENCE.match(c) or DELEGATED.match(c) or
                re.search(r"\b(?:do not|don't|never|avoid|instead of|without) (?:a |the )?(?:source[ -])?port", c, re.I))
               for c in owner_clauses(text))


CONDITIONAL = re.compile(r"^\s*(if|when|only if|unless|dac[aă]|c[aâ]nd)\b", re.I)
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]?\])\s+(.+)$")
SECTION = re.compile(r"^\s*(?:#{1,4}\s*)?(acceptance criteria[^\n]*|expected output|requirements?|must|deliverables?|"
                     r"criterii de acceptare|cerin[tț]e)\s*:?\s*(.*)$", re.I)
ACCEPT_LINE = re.compile(r"^\s*[-*]?\s*\**(C\d{1,3}|R\d{1,3})\**\s*[:—–-]+\s*\**(done|not done|n/?a|partial|skipped|"
                         r"blocked|f[aă]cut|nef[aă]cut)\**\s*(?:[:—–-]+\s*(.*))?$", re.I)
CITE = re.compile(r"`([^`\s]+\.[A-Za-z0-9]{1,8})`(?:\s*(?:[:(—–-]|symbol|contains)?\s*`([^`]{2,200})`)?"
                  r"|(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z][A-Za-z0-9]{0,7})(?:\s*\(\s*`?([^`)]{2,200})`?\s*\))?")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*`#>]+", "", text or "")).strip()


def _criterion(cid: str, text: str, source: str) -> dict:
    text = _clean(text)[:300]
    level = "optional" if OPTIONAL.search(text) else "conditional" if CONDITIONAL.search(text) else "mandatory"
    if PREFERENCE.match(text):
        level = "preference"
    elif DELEGATED.match(text):
        level = "delegated"
    needs = [k for k, rx in NEEDS.items() if rx.search(text)]
    return {"id": cid, "text": text, "level": level, "source": source, "needs": needs}


def _sections(prompt: str) -> dict:
    """Split NOVA's request prompt (tickets.Tickets._prompt) into its parts; plain task prompts are all 'request'."""
    out = {"request": [], "acceptance": [], "expected": []}
    cur, gap = "request", False
    for line in (prompt or "").splitlines():
        if not line.strip():
            gap = True
            continue
        if gap and cur != "request" and not BULLET.match(line):
            cur = "request"                     # a section ends at a blank line followed by ordinary text
        gap = False
        m = SECTION.match(line)
        if m:
            head = m.group(1).lower()
            cur = "expected" if head.startswith("expected") else "acceptance"
            if m.group(2).strip():
                out[cur].append(m.group(2).strip())
            continue
        if re.match(r"^\s*Request NOVA-\d+ · ", line):           # NOVA's own profile brief, not a requirement
            cur = "request"
            continue
        out[cur].append(line)
    return out


def build_checklist(prompt: str) -> dict:
    """{criteria: [...], needs: {...}} from the request. Mandatory unless the text says optional or conditional."""
    parts = _sections(prompt)
    criteria: list[dict] = []

    def add(text: str, source: str) -> None:
        if len(criteria) < MAX_CRITERIA and len(_clean(text)) >= 4:
            criteria.append(_criterion(f"C{len(criteria) + 1}", text, source))

    for source in ("acceptance", "expected"):
        lines = [x for x in parts[source] if x.strip()]
        bullets = [BULLET.match(x).group(1) for x in lines if BULLET.match(x)]
        if bullets:
            for line in lines:
                bullet = BULLET.match(line)
                add(bullet[1] if bullet else line, source)
        elif lines:
            add(" ".join(lines), source)
    req = parts["request"]
    bullets = [BULLET.match(x).group(1) for x in req if BULLET.match(x)]
    directives = [c for line in req if not BULLET.match(line) for c in owner_clauses(line)
                  if source_port(c) or PRIORITY.search(c) or PREFERENCE.match(c) or DELEGATED.match(c)]
    for b in dict.fromkeys(directives + bullets):
        add(b, "request")
    if not criteria:
        add(" ".join(x.strip() for x in req if x.strip())[:300] or "The request as described", "request")
    whole = prompt or ""
    needs = {k: bool(rx.search(whole)) for k, rx in NEEDS.items()}
    checklist = {"criteria": criteria, "needs": needs}
    if source_port(prompt):
        checklist["source_port"] = True
    return checklist


def add_criterion(checklist: dict, text: str, source: str = "revision") -> dict:
    if source_port(text):
        checklist["source_port"] = True
    crit = checklist.setdefault("criteria", [])
    n = 1 + sum(1 for c in crit if c["id"].startswith("R"))
    if len(crit) < MAX_CRITERIA + 10 and len(_clean(text)) >= 4:
        c = _criterion(f"R{n}", text, source)
        if c["level"] not in ("preference", "delegated"):
            c["level"] = "mandatory"
        crit.append(c)
        for k in c["needs"]:
            checklist.setdefault("needs", {})[k] = True
    return checklist


def add_standard_criteria(checklist: dict, items: list[dict], source: str = "operability") -> dict:
    """NOVA's own mandatory criteria (e.g. operability for new visual apps): numbered after the request's, with the
    checks they link to set explicitly (not guessed from the wording)."""
    crit = checklist.setdefault("criteria", [])
    for it in items:
        if any(c.get("text") == _clean(it["text"])[:300] for c in crit):
            continue
        n = 1 + sum(1 for c in crit if c["id"].startswith("C"))
        c = {"id": f"C{n}", "text": _clean(it["text"])[:300], "level": "mandatory", "source": source,
             "needs": [k for k in it.get("needs", [])]}
        crit.append(c)
        for k in c["needs"]:
            if k in NEEDS:
                checklist.setdefault("needs", {})[k] = True
    return checklist


def prompt_section(checklist: dict) -> str:
    """What the agent is told (compact: measured in docs/QUALITY.md)."""
    rows = "\n".join(f"- {c['id']} ({c['level']}{', NOVA standard' if c.get('source') == 'operability' else ''}): "
                     f"{c['text']}" for c in checklist.get("criteria", []))
    browser = checklist.get("needs", {}).get("browser")
    return ("\n\n## Acceptance checklist (NOVA verifies it after your run)\n" + rows +
            "\nNOVA then checks the result itself: syntax, the project's own tests"
            + (", the page in a real headless browser (rendering, WebGL canvas, errors, mobile width, buttons)" if browser else "")
            + " and the files you cite. A claim without evidence, or contradicted by a check, is not accepted."
            + (" Check the page yourself first with the `playwright-cli` skill on $VELLUR_PREVIEW_URL." if browser else "")
            + "\nAdd this section to your final report, one line per criterion, citing a file and a short exact quote "
              "from it:\n## Acceptance\n- C1: done — `path/to/file.js` `exact text in that file`\n"
              "- C2: not done — reason\n(use `n/a — reason` only for a conditional criterion that does not apply)")


def parse_acceptance(text: str) -> dict:
    """{criterion id: {status, cites: [{path, quote}], note}} from the agent's ## Acceptance section."""
    out: dict = {}
    for line in (text or "").splitlines():
        m = ACCEPT_LINE.match(line)
        if not m:
            continue
        cid, word, rest = m.group(1).upper(), m.group(2).lower(), (m.group(3) or "")
        status = ("done" if word in ("done", "făcut", "facut") else "n/a" if word.replace("/", "") == "na"
                  else "not done")
        cites = []
        for cm in CITE.finditer(rest):
            path, quote = (cm.group(1), cm.group(2)) if cm.group(1) else (cm.group(3), cm.group(4))
            if path and not path.startswith(("http:", "https:")) and "/" not in path[:1]:
                cites.append({"path": path.strip(), "quote": (quote or "").strip()})
        out[cid] = {"status": status, "cites": cites[:6], "note": _clean(rest)[:300]}
    return out


def verify_spec(checklist: dict, claims: dict, tools: bool, previous: Optional[dict] = None,
                design: bool = False, operability: Optional[dict] = None, xbox: Optional[dict] = None) -> dict:
    cites = [{"id": cid, **c} for cid, cl in claims.items() for c in cl["cites"]]
    needs = checklist.get("needs", {})
    spec = {"browser": (bool(needs.get("browser")) or bool(operability)) and not xbox, "responsive": True,
            "tests": True, "syntax": True, "tools": tools, "design": design, "cites": cites[:120],
            "previous": previous or {}}
    if operability:
        spec["operability"] = operability
        if operability.get("godot4"):
            spec["browser"] = operability["godot4"] == "web"
    if xbox:            # native Xbox game (docs/XBOX.md): NOVA's own build instead of a browser page
        spec["xbox"] = {"build_number": int(xbox.get("build_number") or 0)}
    return spec


def _xbox_checks(xf: Optional[dict], presentation: bool = False) -> list:
    """Native build facts → checks. They prove tests, compilation, PE rules and package structure; never execution on
    the console (that is the deployment's and the owner's part, tracked separately in app/xbox.py)."""
    if xf is None:
        return [_check("xbox_build", "Native Xbox build (run by NOVA)", "missing", "the native build was not run")]
    if not xf.get("ran"):
        status = "unavailable" if xf.get("unavailable") else "failed"
        return [_check("xbox_build", "Native Xbox build (run by NOVA)", status, xf.get("reason", ""))]
    if xf.get("engine") == "unity6":
        return _unity_checks(xf, presentation)
    out = []
    t = xf.get("tests") or {}
    if t.get("ran"):
        out.append(_check("xbox_tests", "Headless gameplay tests (run by NOVA)", "passed" if t.get("ok") else "failed",
                          f"{t.get('passed')}/{t.get('total')} checks passed" if t.get("ok")
                          else (t.get("log") or t.get("error") or "")[-500:]))
    elif t.get("ok") is False:
        out.append(_check("xbox_tests", "Headless gameplay tests (run by NOVA)", "failed",
                          f"{t.get('stage', 'tests')}: " + (t.get("log") or t.get("error") or "")[-500:]))
    else:
        out.append(_check("xbox_tests", "Headless gameplay tests (run by NOVA)", "missing",
                          t.get("detail") or "the game has no headless tests"))
    if "playtest" in xf:
        out.extend(_playtest_checks(xf.get("playtest") or {}))
    if "assets" in xf:
        out.extend(_asset_checks(xf.get("assets") or {}, xf.get("playtest")))
    if "audio" in xf:
        out.extend(_audio_checks(xf.get("audio") or {}, xf.get("playtest")))
    out.extend(_web_runtime_checks(xf.get("web")))
    b = xf.get("build") or {}
    stage = b.get("stage", "")
    compiled = b.get("ok") or stage in ("audit", "package")
    out.append(_check("xbox_build", "Native x64 UWP build (compile/link or engine export)", "passed" if compiled else "failed",
                      b.get("compiler", "") if compiled else f"{stage}: {b.get('error', '')} {b.get('log', '')[-400:]}"))
    if compiled:
        a = b.get("audit") or {}
        out.append(_check("xbox_audit", "Executable rules (x64, AppContainer, UWP imports)",
                          "passed" if a.get("ok") else "failed",
                          f"{len(a.get('dlls') or [])} allowed DLLs" if a.get("ok") else "; ".join(a.get("problems") or [])))
        out.append(_check("xbox_package", "Package structure (openappx inspect)", "passed" if b.get("ok") else "failed",
                          f"{xf.get('package')} · {b.get('version')} · {b.get('package_bytes', 0) // 1024} KiB (unsigned)"
                          if b.get("ok") else f"{b.get('error', '')}"))
    return out


def _unity_checks(xf: dict, presentation: bool = False) -> list:
    """Unity games (docs/UNITY.md): NOVA's static check in the workspace, then the project's GitHub Actions run (Unity
    compile + EditMode/PlayMode tests + WebGL build, and on request the UWP package). A CI run that could not happen is
    "unavailable" (never a pass); compiler errors are quoted so the correction run can fix them."""
    out = []
    chk = xf.get("unity_check") or {}
    label = "Unity project check (pins, packages, assembly references, Unity 6 API, C# syntax; run by NOVA)"
    if not chk.get("ran"):
        out.append(_check("unity_check", label, "unavailable", chk.get("detail") or "nova-unity did not run"))
    else:
        out.append(_check("unity_check", label, "passed" if chk.get("ok") else "failed",
                          f"{chk.get('scripts', 0)} scripts, syntax: {chk.get('syntax')}" if chk.get("ok")
                          else "; ".join((chk.get("problems") or [])[:6])))
    for k in ("assets", "audio"):
        if k in xf:
            out.extend((_asset_checks if k == "assets" else _audio_checks)(xf.get(k) or {}, None))
    if isinstance(xf.get("look"), dict):
        out.extend(_presentation_checks(xf["look"], presentation))
    if isinstance(xf.get("pc"), dict):
        out.extend(_pc_checks(xf["pc"]))
    ci = xf.get("ci") or {}
    errs = "; ".join((ci.get("errors") or [])[:6])
    where = f" ({ci.get('url')})" if ci.get("url") else ""
    # An infrastructure failure (Docker, disk, network, licence server; retried once already) is a blocker, never a
    # correction for the agent: its code was not what failed.
    if not ci.get("ran") or ci.get("timed_out") or ci.get("licence") == "missing" or ci.get("failure") == "infrastructure":
        out.append(_check("unity_ci", "Unity compile, tests and builds (GitHub Actions)", "unavailable",
                          (ci.get("reason") or "the GitHub Actions run did not happen") + where))
        return out
    jobs = {j.get("name"): j.get("conclusion") for j in ci.get("jobs") or []}
    t = xf.get("tests") or {}
    if t.get("ran"):
        out.append(_check("xbox_tests", "Unity tests (EditMode + PlayMode, GitHub Actions)", "passed" if t.get("ok") else "failed",
                          f"{t.get('passed')}/{t.get('total')} passed ({', '.join(t.get('modes') or [])})" if t.get("ok")
                          else ("; ".join(t.get("failures") or []) or f"{t.get('failed')} failed") + where))
    elif jobs.get("test") == "failure":
        out.append(_check("xbox_tests", "Unity tests (EditMode + PlayMode, GitHub Actions)", "failed",
                          (errs or "the test job failed (compile error?)") + where))
    else:
        out.append(_check("xbox_tests", "Unity tests (EditMode + PlayMode, GitHub Actions)", "missing",
                          t.get("detail") or "no Unity test results"))
    web = xf.get("web") or {}
    out.append(_check("unity_web_build", "Unity WebGL build (GitHub Actions)",
                      "passed" if jobs.get("web") == "success" and web.get("ok") else "failed",
                      f"{web.get('files')} files, {int(web.get('bytes') or 0) // 1048576} MB" if web.get("ok")
                      else (web.get("error") or errs or f"web job: {jobs.get('web')}") + where))
    out.extend(_web_runtime_checks(web))
    if ci.get("mode") == "xbox":
        b = xf.get("build") or {}
        out.append(_check("xbox_build", "Unity UWP build + msbuild package (GitHub Actions, unsigned)",
                          "passed" if b.get("ok") else "failed",
                          f"{xf.get('package')} · {b.get('version')} · {int(b.get('package_bytes') or 0) // 1048576} MB"
                          if b.get("ok") else (b.get("error") or errs or f"uwp job: {jobs.get('uwp')}") + where))
    return out


def _pc_checks(pc: dict) -> list:
    """NOVA's playtest in the owner's real Unity Editor (docs/GAME-STUDIO.md, "Agent playtests"): the task's commit,
    compiled and tested there, NovaMetrics against nova-game.json. Facts from the relay only, never the agent's report.
    When the game declares targets, a playtest that could not run is "unavailable" (never a pass); otherwise it is
    reported without blocking."""
    from .gametargets import describe
    if not pc.get("ran"):
        return [_check("pc_playtest", "Playtest in the owner's Unity Editor (NOVA)",
                       "unavailable" if pc.get("required") else "skipped", pc.get("reason") or "did not run")]
    out = []
    if pc.get("errors"):
        out.append(_check("pc_playtest", "Playtest in the owner's Unity Editor (NOVA)", "failed",
                          "compile errors on the PC: " + "; ".join(f"{e.get('file')}:{e.get('line')} {e.get('message')}"
                                                                    for e in pc["errors"][:6])))
        return out
    tests = pc.get("tests") or {}
    fails = [f"{mode}: {f.get('name')} — {f.get('message')}" for mode, t in tests.items() for f in (t.get("Failed") or [])]
    broken = [f"{mode}: {t.get('Status')} {t.get('Message') or ''}".strip() for mode, t in tests.items()
              if t.get("Status") not in ("Passed", "NoTestsFound") and not t.get("Failed")]
    summary = ", ".join(f"{m} {t.get('PassedCount', 0)}/{t.get('TestCount', 0)}" for m, t in tests.items())
    if pc.get("shots"):
        summary += f" · captures: `nova-director shots {pc.get('job')}`"
    out.append(_check("pc_playtest", "Playtest in the owner's Unity Editor (NOVA)",
                      "passed" if pc.get("ok") and not fails and not broken else "failed",
                      (summary or pc.get("detail") or "") if pc.get("ok") and not fails and not broken
                      else "; ".join((fails + broken)[:6]) + f" (NOVA playtest job {pc.get('job')}: `nova-director shots "
                      f"{pc.get('job')}` downloads its captures; `nova-director playtest` reruns it)"))
    rows = pc.get("targets") or []
    if pc.get("metrics") is None:
        out.append(_check("game_targets", "Game targets measured in the Editor (nova-game.json)",
                          "unavailable" if pc.get("required") else "skipped",
                          "no NovaMetrics from the playtest (call NovaPlaytest.Begin/Finish in the PlayMode tests)"))
    elif rows:
        bad = [r for r in rows if r["state"] != "ok"]
        out.append(_check("game_targets", "Game targets measured in the Editor (nova-game.json)",
                          "failed" if bad else "passed",
                          "; ".join(describe(r) + (" — missing" if r["state"] == "missing" else "") for r in bad[:8])
                          if bad else f"{len(rows)} targets met"))
    return out


def _web_runtime_checks(web) -> list:
    """Browser runtime health (docs/RUNTIME-INTEGRITY.md): nova-webcheck played the real browser build for a while
    (menu idle, gameplay, pause, background, controller reconnect). Starting, rendering and passing unit tests do not
    make a game healthy: an error storm, recurring errors, a crash, a hang, uncontrolled growth or NaN in the game's
    state fail the delivery. A check that could not run is "unavailable" (never a pass). Browser evidence only: it says
    nothing about the native package or the console."""
    if not isinstance(web, dict) or not web.get("ok") or "runtime" not in web:
        return []
    rt = web.get("runtime") or {}
    label = "Browser runtime health (real web build, sustained run)"
    if not rt.get("ran"):
        return [_check("web_runtime_health", label, "unavailable", rt.get("detail") or rt.get("error") or "the check did not run")]
    errs = rt.get("errors") or {}
    phases = ", ".join(p.get("name", "?") for p in (rt.get("phases") or [])[:12])
    summary = (f"{rt.get('verdict')}: {errs.get('total', 0)} errors ({errs.get('unique', 0)} unique, "
               f"{errs.get('rate_per_s', 0)}/s) over {rt.get('seconds')} s; phases {phases}")
    if rt.get("ok"):
        extra = "; ".join((rt.get("warnings") or [])[:3])
        return [_check("web_runtime_health", label, "passed", summary + (f"; warnings: {extra}" if extra else ""))]
    return [_check("web_runtime_health", label, "failed", "; ".join((rt.get("problems") or [])[:4]) or summary)]


def visual_summary(scenes: list) -> dict:
    """Scene facts from the rendered playtest (nova_playtest.gd) → what the game draws. Largest value per field."""
    keys = ("meshes", "imported_meshes", "primitive_meshes", "textured_materials", "skeletons", "animations_playing",
            "lights", "shadow_lights", "particles", "audio_playing")
    agg = {k: max([int((sc or {}).get(k) or 0) for sc in scenes] or [0]) for k in keys}
    agg["greybox"] = agg["imported_meshes"] == 0 and agg["textured_materials"] == 0
    return agg


def _playtest_checks(pt: dict) -> list:
    """Game Quality Engine (docs/GAMECRAFT.md). Functional playability: the game was played with a virtual controller
    under Xvfb (software renderer) and its expectations held, no frame was blank and no script error was logged.
    Visual completeness is advisory: it counts what the scene draws (imported models, textures, rigs, animations,
    lights); it can flag a greybox, never judge art. Neither proves anything about the console."""
    label = "Rendered playtest (virtual controller, software renderer)"
    if not pt.get("ran"):
        if pt.get("ok") is False:
            return [_check("xbox_playtest", label, "failed", f"{pt.get('stage', 'playtest')}: {pt.get('error') or ''}")]
        return [_check("xbox_playtest", label, "unavailable", pt.get("detail") or pt.get("error") or "the playtest did not run")]
    scen = pt.get("scenarios") or []
    probs = [f"{sc.get('scenario')}: {p}" for sc in scen for p in (sc.get("problems") or []) if not p.startswith("integrity:")]
    exp = [e for sc in scen for e in (sc.get("expects") or [])]
    passed = sum(1 for e in exp if str(e).startswith("PASS"))
    kind = "NOVA's default smoke run" if pt.get("default") else f"{len(scen)} scenario(s)"
    out = [_check("xbox_playtest", label, "failed" if probs or not scen else "passed",
                  "; ".join(probs[:5]) if probs else f"{kind}, {passed}/{len(exp)} expectations, frames not blank, no script errors")]
    v = visual_summary([sc.get("scene") for sc in scen])
    facts = (f"{v['imported_meshes']} imported / {v['primitive_meshes']} primitive meshes, {v['textured_materials']} textured "
             f"materials, {v['skeletons']} rigs, {v['animations_playing']} animations playing, {v['lights']} lights")
    out.append(_check("xbox_visual", "Visual completeness (advisory)", "warning" if v["greybox"] else "passed",
                      ("greybox: only engine primitives and flat colours; " if v["greybox"] else "") + facts, mandatory=False))
    out.extend(_integrity_checks(scen))
    return out


def _integrity_checks(scen: list) -> list:
    """Runtime integrity (docs/GAME-FEEL.md), sampled by the playtest adapter every physics frame while the player is
    alive: never below the floor, the camera not inside solid geometry, eye height in range. Mandatory once the game
    exposes its player (group "player"); without one it is a warning: integrity was not measured, so nothing passes."""
    label = "Runtime integrity: floor, solids, camera (rendered playtest)"
    igs = [(sc.get("scenario"), sc.get("integrity")) for sc in scen if isinstance(sc.get("integrity"), dict)]
    seen = [(n, ig) for n, ig in igs if ig.get("player_seen") and ig.get("alive_frames")]
    if not seen:
        if not igs:
            return []
        return [_check("xbox_runtime_integrity", label, "warning", "not measured: no node in group \"player\" was alive "
                       "during the playtest; put the player in that group with nova_state() (alive)", mandatory=False)]
    probs = [f"{sc.get('scenario')}: {p}" for sc in scen for p in (sc.get("problems") or []) if p.startswith("integrity:")]
    frames = sum(int(ig.get("alive_frames") or 0) for _, ig in seen)
    if probs:
        return [_check("xbox_runtime_integrity", label, "failed", "; ".join(probs[:4]))]
    return [_check("xbox_runtime_integrity", label, "passed",
                   f"{frames} physics frames sampled in {len(seen)} scenario(s): never below the floor, camera not inside "
                   "solids (Linux runtime, software renderer; not the console)")]


def _audio_checks(a: dict, pt: Optional[dict]) -> list:
    """Audio measurements (advisory, docs/GAME-FEEL.md): ffmpeg levels of the game's sound files (silent, very quiet,
    mostly silence, very short), whether a measured level table ships, and sounds stacked in one frame during the
    playtest. Measurements, never a verdict on how the game sounds: a person listens."""
    label = "Audio measurements (advisory: not a judgement of the mix)"
    if not a.get("ran"):
        return []
    if a.get("ok") is False:
        return [_check("xbox_audio", label, "warning", a.get("error") or "measurement failed", mandatory=False)]
    notes = []
    for f in (a.get("flagged") or [])[:3]:
        notes.append(f"{f['file']}: {f['flags'][0]}")
    stacked = []
    for sc in (pt or {}).get("scenarios") or []:
        ig = sc.get("integrity") or {}
        limit = int((ig.get("settings") or {}).get("max_same_sound_per_frame", 3))
        if int(ig.get("max_same_sound_per_frame") or 0) > limit:
            stacked.append(f"{ig.get('worst_sound')} started {ig['max_same_sound_per_frame']}× in one frame ({sc.get('scenario')})")
    table = a.get("level_table") or ""
    warn = bool(notes or stacked or not table)
    detail = f"{a.get('files', 0)} sound files measured, {a.get('flagged_count', 0)} flagged; " + (
        f"level table {table}" if table else "no measured level table (nova-assets audio --write …)")
    if notes:
        detail += "; " + "; ".join(notes)
    if stacked:
        detail += "; stacking: " + "; ".join(stacked[:2])
    return [_check("xbox_audio", label, "warning" if warn else "passed", detail + ". A person must listen.", mandatory=False)]


def _presentation_checks(look: dict, required: bool) -> list:
    """NOVA's presentation standard for Unity games (owner decision 2026-12-07: "no more sketches"): real imported 3D
    models with a licence ledger, including a character model, instead of a world of primitive shapes. Mandatory when
    the checklist carries the standard (new game or a request about its look), advisory otherwise. Counted from the
    project's files by NOVA, never from the agent's report."""
    label = "Presentation: real 3D models and characters, not a greybox of primitives (NOVA standard)"
    models, chars, prims = int(look.get("models") or 0), int(look.get("character_models") or 0), int(look.get("primitives") or 0)
    problems = []
    if models < 3:
        problems.append(f"only {models} imported 3D model file(s)" + (f" while the code creates {prims} primitive shape(s)" if prims else ""))
    if not chars:
        problems.append("no character model: the player and characters are primitive shapes")
    if models and not look.get("ledger"):
        problems.append("models are not imported with nova-assets (no assets.lock.json: licences not recorded)")
    hint = ("import CC0 models with nova-assets (e.g. quaternius-animated-human for characters, kenney-pirate-kit or "
            "kenney-nature-kit for props) into Assets/Resources/Models and use them instead of primitives")
    if not problems:
        return [_check("unity_presentation", label, "passed",
                       f"{models} models ({chars} character), {look.get('textures', 0)} textures, licences recorded",
                       mandatory=required)]
    return [_check("unity_presentation", label, "failed" if required else "warning",
                   "; ".join(problems) + ". Fix: " + hint, mandatory=required)]


def _asset_checks(a: dict, pt: Optional[dict]) -> list:
    """Asset licences (docs/GAMECRAFT.md): with an assets.lock.json, `nova-assets check` must pass (mandatory). Without
    one, a game whose playtest draws imported models gets an advisory warning: their licences are not traced."""
    label = "Third-party assets: ledger, hashes, licences, credits"
    if a.get("ran"):
        probs = a.get("problems") or ([a["error"]] if a.get("error") else [])
        detail = ("; ".join(probs[:4]) if probs else
                  f"{a.get('files')} files from {len(a.get('sources') or [])} source(s), licences {', '.join(a.get('licences') or [])}, "
                  "CREDITS.md current" + (f"; {a['warnings'][0]}" if a.get("warnings") else ""))
        return [_check("xbox_assets", label, "failed" if probs or a.get("ok") is False else "passed", detail)]
    imported = visual_summary([sc.get("scene") for sc in (pt or {}).get("scenarios") or []])["imported_meshes"]
    if imported and not a.get("unavailable"):
        return [_check("xbox_assets", label, "warning", f"the game draws {imported} imported meshes but has no assets.lock.json: "
                       "import third-party files with nova-assets so their source and licence are recorded", mandatory=False)]
    return []


def _check(cid: str, label: str, status: str, detail: str = "", mandatory: bool = True) -> dict:
    return {"id": cid, "label": label, "status": status, "detail": detail[:600], "mandatory": mandatory}


def judge(checklist: dict, claims: dict, facts: dict, claim: str, tools: bool = False, design: bool = False,
          operability: Optional[dict] = None, xbox: bool = False) -> dict:
    """Delivery verdict from trusted facts. statuses: passed | failed | missing | unavailable | skipped | warning."""
    checks: list[dict] = []
    needs = checklist.get("needs", {})
    if (operability or {}).get("infrastructure"):
        # Infrastructure work (plumbing, this checker) is proven by the project's own tests. Its live preview is the
        # product's own shell (for NOVA, the dashboard), which is correctly not the deliverable's canvas: a word like
        # "WebGL" in the request must not demand a canvas there. Real 3D work is classified visual_3d/new_app/redesign/
        # feature and keeps the requirement. Rendering/responsive/interaction checks still run, so a broken preview
        # (e.g. react_build_missing) is still caught.
        needs = {**needs, "webgl": False}
    changed = facts.get("changed") or []
    web_changed = any(WEB_FILE.search(p) for p in changed)

    if checklist.get("source_port"):
        proof = facts.get("source_port") or {}
        checks.append(_check("source_port", "Original source exercised by the product",
                             "passed" if proof.get("verified") else "missing" if proof.get("measured") else "unavailable",
                             proof.get("detail") or "Original source use has no independent runtime evidence."))
    todos = facts.get("todos") or {}
    if todos.get("recorded"):
        open_items = todos.get("open") or []
        passed_tests = (facts.get("tests") or {}).get("exit") == 0
        stale = bool(open_items) and claim == "COMPLETE" and bool(checklist.get("criteria")) and passed_tests
        checks.append(_check("todos", "Agent's own todo list", "warning" if stale else "failed" if open_items else "passed",
                             ("still open: " + "; ".join(x["content"] for x in open_items[:6])) if open_items
                             else f"{todos.get('total', 0)} items, all completed", mandatory=not stale))

    syn = facts.get("syntax")
    if syn and syn.get("results"):
        bad = [r for r in syn["results"] if r.get("exit") != 0]
        status = ("failed" if any(r.get("exit") not in (None, 0) and r["exit"] > 0 for r in bad)
                  else "unavailable" if bad else "passed")
        checks.append(_check("syntax", "Syntax of changed files", status,
                             "; ".join(f"{r['command']}: {r['output'][-200:]}" for r in bad[:3]) if bad
                             else f"{len(syn['results'])} check(s) passed"))

    tests = facts.get("tests")
    if facts.get("rendering_policy"):
        policy = facts["rendering_policy"]
        checks.append(_check("renderer_classification", "Known unsafe renderer classification", policy["status"],
                             "; ".join(f"{f['file']}:{f['line']} — {f['problem']}" for f in policy.get("findings", [])) or
                             ("Source inspection was partial; no known match in inspected files" if policy["status"] == "warning" else
                              "No known browser-family/software-renderer substitution found in the inspected application code")))
    if (tests or {}).get("warnings"):
        leak_warning = any(re.search(r"leaked at exit|resources still in use at exit", w) for w in tests["warnings"])
        strict_cleanup = leak_warning and any(c.get("level") == "mandatory" and re.search(
            r"(?:zero|no)\s+(?:resource\s+)?leaks|leak.free", c.get("text", ""), re.I) for c in checklist.get("criteria", []))
        checks.append(_check("test_cleanup", "Engine cleanup diagnostics", "failed" if strict_cleanup else "warning",
                             "; ".join(tests["warnings"])[:500], mandatory=strict_cleanup))
    if facts.get("unstable_checks"):
        checks.append(_check("test_stability", "Consistent verification on unchanged inputs", "unavailable",
                             "Pass/fail changed without a source repair: " + "; ".join(facts["unstable_checks"])[:500] +
                             ". Preserve failing evidence and investigate timing, seeds, resources or shared state; do not rerun to green."))
    tests_required = any("tests" in c.get("needs", []) and c.get("level") == "mandatory"
                         for c in checklist.get("criteria", []))
    if tests is not None:
        if tests.get("reused"):
            checks.append(_check("tests", "Project tests (run by NOVA)", "passed", "unchanged since they passed"))
        elif tests.get("ran"):
            code = tests.get("exit")
            ok = code == 0
            status = "passed" if ok else "unavailable" if code is None or code < 0 else "failed"
            checks.append(_check("tests", "Project tests (run by NOVA)", status,
                                 f"{tests.get('command')} → exit {tests.get('exit')}" + ("" if ok else f": {tests.get('output', '')[-400:]}")))
        else:
            checks.append(_check("tests", "Project tests (run by NOVA)", "unavailable" if tests_required else "skipped",
                                 tests.get("reason", ""), mandatory=tests_required))
    elif tests_required and "tests" not in (facts.get("reused") or []):
        checks.append(_check("tests", "Project tests (run by NOVA)", "unavailable", "no project test result"))

    force_game = (operability or {}).get("verification_profile") == "game"
    browser_needed = ((bool(needs.get("browser")) or force_game) and not xbox) or web_changed
    godot = (operability or {}).get("godot4")
    if godot:
        browser_needed = godot == "web"
        native = facts.get("godot4") or {}
        checks.append(_check("godot4_scene", "Godot 4 main scene (headless)",
                             native.get("status", "unavailable"), native.get("detail", "Godot 4 check did not run")))
    if xbox and (facts.get("xbox") or {}).get("engine") == "unity6":
        # A Unity project carries NOVA's WebGL template (index.html, nova-live.js), but it has no page to preview: its
        # browser build comes from GitHub Actions and nova-webcheck plays it (unity_web_build, web_runtime_health).
        browser_needed = False
    if xbox:
        presentation = any(c.get("source") == "presentation" for c in checklist.get("criteria", []))
        checks.extend(_xbox_checks(facts.get("xbox"), presentation))
    br = facts.get("browser")
    if godot == "web":
        boot = [v.get("godot4") or {} for v in (br or {}).get("viewports", [])]
        status = "unavailable" if not boot or any(b.get("status") == "unavailable" for b in boot) else (
            "passed" if all(b.get("status") == "passed" for b in boot) else "failed")
        checks.append(_check("godot4_web", "Godot 4 Web export starts in the browser", status,
                             "; ".join(b.get("reason", "") for b in boot if b.get("reason"))))
    if browser_needed:
        if br is None and "browser" in (facts.get("reused") or []):
            checks.append(_check("browser", "Page in a real browser", "passed", "web files unchanged since it passed"))
        elif br is None:
            checks.append(_check("browser", "Page in a real browser", "missing", "the browser check was not run"))
        elif not br.get("ran", br.get("ok")):
            status = "unavailable" if br.get("unavailable") else "missing"
            checks.append(_check("browser", "Page in a real browser", status, br.get("reason", "")))
        else:
            vps = br.get("viewports") or []
            coverage = br.get("coverage") or {}
            unmeasured = set(coverage.get("requested", [])) - set(coverage.get("measured", []))
            if unmeasured:
                checks.append(_check("browser_coverage", "Requested browser coverage", "unavailable",
                                     "Not measured after an unavailable prerequisite: " + ", ".join(sorted(unmeasured))))
            game = br.get("profile") == "game"
            if force_game and not game:
                checks.append(_check("gameplay", "Reach the playable game", "unavailable",
                                     "the browser did not return gameplay evidence for this profile"))
            gameplay = [v for v in vps if (v.get("gameplay") or {}).get("status") == "passed"]
            if game:
                checks.extend(_gameplay_checks(vps))
                if (operability or {}).get("touch") and (operability or {}).get("gameplay_inputs"):
                    phone = next((v for v in vps if v["name"] == "mobile"), {})
                    inputs = [phone.get("mobile_gameplay") or {"status": "unavailable", "reason": "mobile inputs were not measured"}]
                    if (operability or {}).get("orientation"):
                        inputs += [step.get("input") or {"status": "unavailable", "reason": "rotated input was not measured"}
                                   for step in (phone.get("orientation") or {}).get("steps") or []]
                    if (operability or {}).get("orientation") and len((phone.get("orientation") or {}).get("steps") or []) != 2:
                        inputs.append({"status": "unavailable", "reason": "portrait/landscape input outcomes are missing"})
                    status = "failed" if any(x["status"] == "failed" for x in inputs) else "missing" if any(x["status"] == "missing" for x in inputs) else "unavailable" if any(x["status"] != "passed" for x in inputs) else "passed"
                    checks.append(_check("mobile_gameplay", "Directional and simultaneous gameplay touch controls", status,
                                         "; ".join(x.get("reason", "") for x in inputs)))
                if (operability or {}).get("visual_states"):
                    scenarios = [item for v in vps for item in v.get("inventory") or [] if item.get("visual_state") or item.get("visual")]
                    targets = {v["name"] for v in vps if v["name"] in ("desktop", "mobile")}
                    coverage = bool(targets) and all(sum(item.get("viewport") == name for item in scenarios) >= 2
                                                     for name in targets)
                    checks.append(_check("gameplay_states", "Gameplay across lighting/weather transitions",
                                         "passed" if coverage else "missing",
                                         "two transition checks executed per requested desktop/phone viewport" if coverage else
                                         "declare two representative transitions, including the darkest playable state, in .nova/controls.json with expect.gameplay_visible"))
            errors = [f"{v['name']}: {e}" for v in vps for e in (v.get("page_errors") or [])]
            failed_req = [f"{v['name']}: {e}" for v in vps for e in (v.get("failed_requests") or [])]
            load = [f"{v['name']}: {v['load_error']}" for v in vps if v.get("load_error")]
            blank = [v["name"] for v in (gameplay if game else vps) if v.get("blank")]
            problems = load + errors[:5] + failed_req[:5] + [f"{n}: the page is blank" for n in blank]
            checks.append(_check("browser", "Page in a real browser", "failed" if problems else "passed",
                                 "; ".join(problems) if problems else
                                 f"loaded and rendered in {', '.join(v['name'] for v in vps)} ({br.get('version') or (br.get('browser') or {}).get('version', '')})"
                                 + ("; emulated viewports in Chromium, not physical devices" if br.get("emulated") else "")))
            console = [e for v in vps for e in (v.get("console_errors") or [])]
            if console:
                checks.append(_check("console", "Browser console", "warning", "; ".join(console[:4]), mandatory=False))
            shots = [v["screenshot"] for v in vps if v.get("screenshot")]
            checks.append(_check("screenshots", "Screenshots taken by NOVA", "passed" if shots else "missing",
                                 ", ".join(shots) if shots else "no screenshot could be taken"))
            if needs.get("webgl"):
                gl2 = (br.get("webgl2") or {}).get("supported")
                rendered_vps = gameplay if game else vps
                ctxs = {c.get("type") for v in rendered_vps for c in (v.get("contexts") or []) if c.get("ok")}
                canv = [c for v in rendered_vps for c in (v.get("canvases") or [])]
                if game and not gameplay:
                    checks.append(_check("webgl", "WebGL rendering", "unavailable", "gameplay could not be reached"))
                elif not gl2:
                    checks.append(_check("webgl", "WebGL rendering", "unavailable", "the browser has no WebGL2"))
                elif not ({"webgl2", "webgl", "experimental-webgl"} & ctxs):
                    checks.append(_check("webgl", "WebGL rendering", "failed", "the page never created a WebGL context"))
                elif not canv or not all(c.get("rendered") for c in canv if c.get("area")):
                    checks.append(_check("webgl", "WebGL rendering", "failed",
                                         "a canvas stayed empty (no visible pixels) in: " +
                                         ", ".join(v["name"] for v in vps if any(not c.get("rendered") for c in v.get("canvases") or []))))
                else:
                    checks.append(_check("webgl", "WebGL rendering", "passed",
                                         f"{'/'.join(sorted(ctxs))} context, {len(canv)} canvas capture(s) with visible pixels"))
            mob = next((v for v in vps if v["name"] == "mobile"), None)
            if mob is not None:
                checks.append(_check("responsive", "Phone width (390 px)", "failed" if mob.get("overflow_x") else "passed",
                                     "the page scrolls sideways on a phone" if mob.get("overflow_x") else "no horizontal overflow",
                                     mandatory=bool(needs.get("responsive"))))
            inter = (vps[0].get("interactions") if vps else None) or {}
            if any(v.get("controls") for v in vps):
                checks.append(_controls_check(vps, needs))
            elif inter.get("clicked"):
                bad = inter.get("errors") or []
                checks.append(_check("interaction", "Buttons clicked by NOVA", "failed" if bad else "passed",
                                     ("errors after clicking: " + "; ".join(bad[:3])) if bad else f"{inter['clicked']} button(s), no errors",
                                     mandatory=bool(bad) or bool(needs.get("interaction"))))
            elif needs.get("interaction"):
                checks.append(_check("interaction", "Buttons clicked by NOVA", "warning", "no clickable button was found",
                                     mandatory=False))
            op = dict(operability or {})
            if game and gameplay:
                op["workspace"] = True
            checks.extend(_operability_checks(br, gameplay if game else vps, op))
            pacing = [f"{v['name']}: p95 {p['p95_ms']} ms, {p['over_50_ms']}/{p['frames']} frames over 50 ms"
                      + (f", {p['script_ms']} ms in scripts on long frames" if p.get("script_ms") else "")
                      for v in vps if (p := v.get("performance"))]
            if pacing:
                renderer = (br.get("webgl2") or {}).get("renderer") or "renderer unspecified"
                checks.append(_check("frame_pacing", "Frame pacing in the test browser", "warning",
                                     "; ".join(pacing) + f". {renderer}. Emulated viewport, not a physical device benchmark.",
                                     mandatory=False))
            axe = (vps[0].get("axe") if vps else None) or []
            serious = [a for a in axe if a.get("impact") in ("serious", "critical")]
            if any(a.get("id") == "color-contrast" for a in serious):
                checks.append(_check("text_contrast", "Readable interface text", "failed",
                                     "axe-core found text below the WCAG AA contrast threshold in the visible interface"))
            if axe or (vps and "axe" in vps[0]):
                checks.append(_check("accessibility", "Accessibility (axe-core)", "warning" if serious else "passed",
                                     "; ".join(f"{a['id']} ({a['nodes']})" for a in serious[:5]) if serious else "no serious issues",
                                     mandatory=False))

    if design:
        checks.append(_design_check(facts))

    if tools:
        tf = facts.get("tools") or {}
        checks.append(_check("tools", "REA was really called", "passed" if tf.get("rea_completed") else "failed",
                             f"{tf.get('rea_completed', 0)} completed REA call(s) recorded by OpenCode"))
        checks.append(_check("evidence", "Evidence file (.nova/evidence)", "passed" if tf.get("evidence") else "failed",
                             "; ".join(tf.get("evidence_problems") or []) or ("valid" if tf.get("evidence") else "missing or invalid")))

    for vp in (br or {}).get("viewports") or []:
        three = vp.get("three") or {}
        if three.get("placement"):
            mismatches = [m["name"] for m in three["placement"] if m["state"] == "failed"]
            unobserved = [m["name"] for m in three["placement"] if m["state"] == "unavailable"]
            checks.append(_check("placement", "Sampled original landmark transforms",
                                 "failed" if mismatches else "unavailable" if unobserved else "passed",
                                 "Restore the authored transform: " + ", ".join(mismatches) if mismatches else
                                 "Could not uniquely identify: " + ", ".join(unobserved) if unobserved else
                                 f"{len(three['placement'])} sampled parent-relative transforms match"))
        if three.get("findings"):
            checks.append(_check("three_scene", "Three.js renderer and materials", "warning",
                                 " ".join(f["message"] for f in three["findings"][:3]), mandatory=False))
            break

    if facts.get("placement_required") and not any(c["id"] == "placement" for c in checks):
        checks.append(_check("placement", "Sampled original landmark transforms", "unavailable",
                             "The rendered scene did not expose identifiable landmarks."))

    # Criteria: each mandatory one needs a "done" claim whose citations NOVA found, and linked checks that passed.
    by_cite: dict = {}
    for c in facts.get("cites") or []:
        by_cite.setdefault(c.get("id"), []).append(c)
    status_of = {c["id"]: c["status"] for c in checks}
    criteria = []
    for cr in checklist.get("criteria", []):
        cl = claims.get(cr["id"])
        linked = [k for k in LINKED if k in cr["needs"] and k in status_of]
        linked_bad = [k for k in linked if status_of[k] in ("failed", "missing")]
        linked_blocked = [k for k in linked if status_of[k] == "unavailable"]
        cites = by_cite.get(cr["id"], [])
        good = [c for c in cites if c.get("exists") and c.get("found") is not False]
        if cl is None:
            st, why = "missing", "not reported in the ## Acceptance section"
        elif cl["status"] == "n/a":
            st, why = ("passed", cl["note"] or "does not apply") if cr["level"] == "conditional" else ("failed", "marked n/a but it is " + cr["level"])
        elif cl["status"] != "done":
            st, why = "failed", cl["note"] or "reported as not done"
        elif linked_bad:
            st, why = "failed", "claimed done, but NOVA's check failed: " + ", ".join(linked_bad)
        elif linked_blocked:        # NOVA could not check it (e.g. no browser): a blocker, never a pass nor the agent's fault
            st, why = "unverified", "NOVA could not run its check: " + ", ".join(linked_blocked)
        elif not cites:
            st, why = "missing", "claimed done without citing a file"
        elif not good:
            st, why = "missing", "cited evidence not found: " + "; ".join(
                f"{c['path']}" + (f" does not contain “{c['quote']}”" if c.get("exists") else " does not exist") for c in cites[:3])
        else:
            st = "verified" if linked else "evidenced"
            why = ("checked by NOVA (" + ", ".join(linked) + ") and cited: " if linked else "cited: ") + ", ".join(
                c["path"] for c in good[:3])
        criteria.append({**cr, "status": st, "why": why[:400]})

    # Missing downstream browser evidence is not a new product defect when the prerequisite could not run.
    # Preserve every observed failure (darkness, reversed input, occlusion, script error); only absent evidence is
    # attributed to the unavailable verifier instead of triggering a product correction loop.
    browser_limited = bool(br and (br.get("unavailable") or any(
        (v.get("gameplay") or {}).get("status") == "unavailable" for v in br.get("viewports", []))))
    if browser_limited:
        for check in checks:
            if check["status"] == "missing" and check["id"] in {
                "screenshots", "interaction", "workspace", "panels", "orientation", "touch", "input_integrity", "inventory", "gameplay_states"}:
                check["status"] = "unavailable"
                check["detail"] = "Browser prerequisite unavailable; " + check["detail"]
                check["blocked_by"] = "browser"
    mand_checks = [c for c in checks if c["mandatory"]]
    failed = [c for c in mand_checks if c["status"] in ("failed", "missing")]
    unavailable = [c for c in mand_checks if c["status"] == "unavailable"]
    crit_bad = [c for c in criteria if c["level"] == "mandatory" and c["status"] in ("failed", "missing")]
    if failed or crit_bad:
        delivery = "failed"
    elif unavailable or any(c["level"] == "mandatory" and c["status"] == "unverified" for c in criteria):
        delivery = "unverified"
    else:
        delivery = "verified"
    blockers = [f"{c['label']}: {c['detail']}" for c in unavailable]
    # A game that does not compile is never a meaningful partial delivery: task 56 wrote PARTIAL only because Unity
    # cannot run in the workspace, and a one-line CS0102 then waited hours for the owner. Code the agent broke
    # (NOVA's static Unity check, or a compile failure in GitHub Actions) is corrected whatever the STATUS word.
    ci_compile = (((facts.get("xbox") or {}).get("ci") or {}).get("failure") == "compile")
    code_broken = ci_compile or any(c["id"] == "unity_check" and c["status"] == "failed" for c in failed)
    correctable = delivery == "failed" and (claim in ("COMPLETE", "") or (claim == "PARTIAL" and code_broken))
    if checklist.get("source_port") and not (facts.get("source_port") or {}).get("measured") and not (facts.get("source_port") or {}).get("verified"):
        correctable = False  # polishing or another acceptance citation cannot establish source provenance
    execution_decision = "refine_product" if failed or crit_bad else "deliver_with_limitations" if unavailable or delivery == "unverified" else "deliver"
    maintenance = [{"component":"browser verification", "status":"needs investigation outside the product task",
                    "reason": str(br.get("reason") or "gameplay evidence unavailable")[:400]}] if browser_limited else []
    return {"delivery": delivery, "execution_decision": execution_decision, "maintenance_findings": maintenance,
            "checks": checks, "criteria": criteria, "blockers": blockers,
            "failed": [c["id"] for c in failed] + [c["id"] for c in crit_bad], "correctable": correctable,
            "browser_needed": browser_needed}


LINKED = ("browser", "webgl", "responsive", "interaction", "workspace", "panels", "orientation", "touch",
          "input_integrity", "hover", "mobile_reach", "inventory", "tests", "xbox_tests", "gameplay", "gameplay_visibility")


def _gameplay_checks(vps: list) -> list:
    checks = []
    for key, label in (("gameplay", "Reach the playable game"), ("gameplay_visibility", "Gameplay visibility")):
        rows = []
        targets = vps if key == "gameplay" else [v for v in vps if v["name"] in ("desktop", "mobile")]
        for v in targets:
            facts = v.get("gameplay") or {}
            if key == "gameplay_visibility":
                if facts.get("status") != "passed":
                    continue
                facts = facts.get("visual") or {}
            status = facts.get("status", "unavailable")
            detail = facts.get("reason") or ""
            if key == "gameplay_visibility" and status == "failed":
                l = facts["luma"].get("focus") or facts["luma"]
                detail = (f"two gameplay frames have a nearly black play area (median {l['p50']}/255, "
                          f"90th percentile {l['p90']}/255). Improve playable silhouettes and navigation cues.")
            if status != "passed":
                rows.append((status, f"{v['name']}: {detail or 'not measured'}"))
        if targets:
            status = "failed" if any(s == "failed" for s, _ in rows) else "unavailable" if rows else "passed"
            if key == "gameplay_visibility" and not any((v.get("gameplay") or {}).get("status") == "passed" for v in targets):
                status = "unavailable"
                rows.append((status, "gameplay was not reached"))
            checks.append(_check(key, label, status, "; ".join(m for _, m in rows) or "checked in the playable state"))
    return checks


def _controls_check(vps: list, needs: dict) -> dict:
    """Functional integrity: NOVA activated every visible control (click on desktop, tap on the phone) and observed its
    effect (a DOM change that is not background noise, canvas pixels, a valid downloaded file, navigation, storage,
    audio, clipboard, a request…). A click alone proves nothing."""
    problems, unknown, scanned, where, unsafe = [], [], 0, [], []
    for v in vps:
        c = v.get("controls")
        if not c:
            continue
        scanned += int(c.get("scanned") or 0)
        unsafe += [x.split(" (not activated")[0] for x in c.get("skipped") or [] if "possibly destructive" in x]
        where.append(f"{v['name']} ({c.get('scanned', 0)})")
        problems += [f"{v['name']}: “{n}” did nothing observable" for n in c.get("dead") or []]
        problems += [f"{v['name']}: “{n}” cannot be pressed (another element covers it)" for n in c.get("covered") or []]
        unknown += [f"{v['name']}: “{n}” could not be activated by the browser" for n in c.get("unavailable") or []]
        problems += [f"{v['name']}: “{e['name']}” — {e['why']}" for e in c.get("exports") or []]
        problems += [f"{v['name']}: “{r['name']}” raised an error: {r['errors'][0][:120]}" for r in c.get("results") or [] if r.get("errors")]
    label = "Controls do what they show (NOVA activated each one)"
    if not scanned and not problems and not unknown:
        return _check("interaction", label, "warning", "no visible control was found", mandatory=bool(needs.get("interaction")))
    note = (f"; not pressed (possibly destructive or external): {', '.join(sorted(set(unsafe))[:5])}" if unsafe else "")
    return _check("interaction", label, "failed" if problems else "unavailable" if unknown else "passed",
                  ("; ".join((problems or unknown)[:10]) if problems or unknown else
                   f"{scanned} activation(s) in {', '.join(where)}: each one changed something observable") + note)


def _operability_checks(br: dict, vps: list, op: dict) -> list:
    """Device operability (docs/intelligence/OPERABILITY.md). Mandatory only where the controller's profile asks for it:
    an ordinary page gets the baseline, a viewport app (editor, 3D, map) also gets workspace, panels, rotation, touch."""
    out = []
    full = op.get("matrix") == "full"
    mob = next((v for v in vps if v["name"] == "mobile"), None) or {}
    desk = next((v for v in vps if v["name"] == "desktop"), None) or {}
    pct = lambda x: f"{round((x or 0) * 100)}%"
    hov = vps[0].get("hover_only") if vps else None
    if hov:
        out.append(_check("hover", "No control reachable only by hovering", "failed",
                          "; ".join(f"{h['selector']} reveals {h['controls']} control(s) on :hover only (no touch or keyboard way)" for h in hov[:4]),
                          mandatory=bool(op)))
    elif hov is not None and op:
        out.append(_check("hover", "No control reachable only by hovering", "passed", "no hover-only reveals", mandatory=False))
    reach = mob.get("reach")
    if reach is not None:
        miss = reach.get("missing") or []
        via = reach.get("revealed_by") or {}
        out.append(_check("mobile_reach", "Desktop controls are reachable on the phone", "failed" if miss else "passed",
                          ("not found on the phone (even after opening menus): " + ", ".join(f"“{m}”" for m in miss[:8])) if miss else
                          f"all {reach.get('desktop', 0)} desktop controls are on the phone" + (f" ({len(via)} behind a menu or panel)" if via else ""),
                          mandatory=full and bool(miss)))
    if op.get("workspace"):
        wss = [(v["name"], v["workspace"], v.get("height") or 0) for v in vps if "workspace" in v]
        if not wss:
            out.append(_check("workspace", "Primary workspace visible on every screen", "skipped",
                              "the agent image predates this check", mandatory=False))
        else:
            probs = []
            for name, w, vh in wss:
                if not w:
                    probs.append(f"{name}: no workspace (canvas or viewport) was found")
                elif w["css"]["w"] < 2 or w["css"]["h"] < 2 or (w.get("backing") and not (w["backing"]["w"] > 1 and w["backing"]["h"] > 1)):
                    probs.append(f"{name}: the workspace has no size ({w['css']['w']}×{w['css']['h']} px)")
                elif w["unoccluded"] < 0.2:
                    why = f" (covered by {', '.join(w['occluded_by'])})" if w.get("occluded_by") else (f" (it starts {w['top']} px down the page)" if w.get("top", 0) > vh * 0.5 else "")
                    probs.append(f"{name}: only {pct(w['unoccluded'])} of the screen shows the workspace{why}")
                elif (w.get("aspect_error") or 0) > 0.06:
                    probs.append(f"{name}: the renderer has the wrong aspect ratio (backing {w['backing']['w']}×{w['backing']['h']} for {w['css']['w']}×{w['css']['h']} px)")
            out.append(_check("workspace", "Primary workspace visible on every screen", "failed" if probs else "passed",
                              "; ".join(probs[:6]) if probs else
                              "visible and unobstructed: " + ", ".join(f"{n} {pct(w['unoccluded'])}" for n, w, _ in wss)))
        pn = mob.get("panels")
        if pn is not None:
            if pn.get("needed") and not pn.get("collapsible"):
                out.append(_check("panels", "Panels can be collapsed on the phone", "failed",
                                  "panels cover the workspace on a phone" + (f" ({', '.join(pn['before'].get('occluded_by') or [])})" if pn.get("before") else "")
                                  + " and no control collapses them" + (f" (tried: {', '.join(pn['tried'][:5])})" if pn.get("tried") else "")))
            elif pn.get("needed") and pn.get("state_kept") is False:
                out.append(_check("panels", "Panels can be collapsed on the phone", "failed",
                                  f"“{pn['via']}” frees the workspace, but hiding and restoring the panel lost the app's state"))
            else:
                out.append(_check("panels", "Panels can be collapsed on the phone", "passed",
                                  f"“{pn['via']}” collapses them and restores them with the state kept" if pn.get("needed")
                                  else "the panels leave the workspace visible on a phone"))
    if op.get("orientation"):
        o = mob.get("orientation")
        if o is None:
            out.append(_check("orientation", "Phone rotation (portrait ↔ landscape)", "skipped", "the agent image predates this check", mandatory=False))
        else:
            probs = []
            for st in o.get("steps") or []:
                w = st.get("workspace")
                if not w or w["css"]["w"] < 2 or w["css"]["h"] < 2:
                    probs.append(f"after turning to {st['name']} the workspace has no size")
                elif w["unoccluded"] < 0.2:
                    probs.append(f"after turning to {st['name']} only {pct(w['unoccluded'])} of the screen shows the workspace")
                elif (st.get("aspect_error") or 0) > 0.06:
                    probs.append(f"after turning to {st['name']} the renderer was not resized (backing {w['backing']['w']}×{w['backing']['h']} for {w['css']['w']}×{w['css']['h']} px)")
                elif st.get("rendered") is False:
                    probs.append(f"after turning to {st['name']} the workspace is blank")
            if o.get("state_kept") is False:
                probs.append("the app's state (controls) changed after rotating")
            probs += [f"{step['name']}: gameplay controls hidden or blocked: {', '.join(step['missing_controls'])}"
                      for step in o.get("steps") or [] if step.get("missing_controls")]
            probs += [f"error: {e[:120]}" for e in o.get("errors") or []]
            out.append(_check("orientation", "Phone rotation (portrait ↔ landscape)", "failed" if probs else "passed",
                              "; ".join(probs[:5]) if probs else "portrait → landscape → portrait: workspace resized and visible, state kept (emulated rotation)"))
    if op.get("touch"):
        t = mob.get("touch")
        if t is None:
            out.append(_check("touch", "Touch works on the workspace", "skipped", "the agent image predates this check", mandatory=False))
        else:
            ls = t.get("listeners") or {}
            drag, pinch = str(t.get("drag", "")), str(t.get("pinch", ""))
            probs = []
            if not ls.get("touch") and ls.get("mouse"):
                probs.append(f"the workspace only listens to mouse events ({', '.join(ls['mouse'])}): no touch equivalent")
            if drag == "no change":
                probs.append("a one-finger drag on the workspace changed nothing")
            if drag.startswith("error") or pinch.startswith("error"):
                probs.append((drag if drag.startswith("error") else pinch)[:160])
            if drag == "not run":
                out.append(_check("touch", "Touch works on the workspace", "skipped", "the workspace is not visible on the phone", mandatory=False))
            else:
                out.append(_check("touch", "Touch works on the workspace", "failed" if probs else "passed",
                                  "; ".join(probs) if probs else f"drag: {drag}; pinch: {pinch}"
                                  + (" (pinch did not zoom: fine only if zoom is not a feature)" if pinch == "no change" else "")))
    t = mob.get("touch") or {}
    di = desk.get("input") or {}
    # Input integrity (docs/intelligence/OPERABILITY.md): "something changed" is not enough — direction, release and
    # multi-touch must be correct too. The frames-based touch evidence and the desktop novaProbe() readback feed one
    # check. Reversibility alone cannot see an inverted sign (equal opposite drags still cancel), so the yaw/pitch
    # readback is what catches "dragging right turns the view left".
    if op.get("touch") or di:
        if "reversible" not in t and not di:
            if t.get("drag") != "not run":
                out.append(_check("input_integrity", "Stable, correct input (direction, release, multi-touch)",
                                  "skipped", "the agent image predates this check", mandatory=False))
        else:
            probs, bits, unavailable = [], [], []
            if "reversible" in t and t.get("drag") != "not run" and t.get("reversible") is not None:
                if t.get("reversible") is False:
                    probs.append("two opposite horizontal drags did not undo each other: the look direction is wrong or the gesture is one-way")
                if str(t.get("settle")).startswith("drifting"):
                    probs.append("the view kept moving after the finger lifted (a stuck pointer or input)")
                cancel = str(t.get("cancel", ""))
                if cancel.startswith("stuck"):
                    probs.append("an interrupted (cancelled) gesture left the input stuck: a fresh drag did nothing")
                elif cancel.startswith("error"):
                    probs.append(cancel[:160])
                ap = str(t.get("after_pinch", ""))
                if ap.startswith("stuck"):
                    probs.append("a single drag no longer worked after a two-finger gesture (multi-touch did not release)")
                elif ap.startswith("error"):
                    probs.append(ap[:160])
                if str(t.get("pinch", "")).startswith("error"):
                    probs.append(str(t.get("pinch"))[:160])
                dh = str(t.get("dir_h", ""))
                if dh.startswith("inverted"):
                    probs.append("on the phone, dragging right turned the view left (the look direction is inverted)")
                elif dh.startswith("asymmetric"):
                    probs.append("on the phone, dragging left did not turn the view back")
                elif dh.startswith("weak"):
                    probs.append("on the phone, dragging barely turned the view (the gesture barely works)")
                elif dh != "ok":
                    unavailable.append("mobile camera direction could not be measured without numeric yaw")
                vv = str(t.get("vertical", ""))
                if vv.startswith("inverted"):
                    probs.append("on the phone, dragging up looked down (vertical look is inverted)")
                for value in (t.get("reversible"), t.get("settle"), cancel, ap):
                    if str(value).startswith(("inconclusive", "unavailable")):
                        unavailable.append("mobile gesture recovery or release could not be measured")
                        break
                bits.append(f"reversible: {t.get('reversible')}; direction: {t.get('dir_h')}; settles after release: {t.get('settle')}; "
                            f"interrupted gesture: {t.get('cancel')}; after two-finger: {t.get('after_pinch')}; vertical look: {t.get('vertical')}")
            if di:
                probe = str(di.get("probe", ""))
                if probe.startswith("error"):
                    probs.append("the app's novaProbe() readback failed: " + probe[:140])
                elif probe == "present":
                    d = str(di.get("direction", ""))
                    if d.startswith("inverted"):
                        probs.append("on desktop, dragging right turned the view left (the look direction is inverted)")
                    elif d.startswith("asymmetric"):
                        probs.append("on desktop, dragging left did not turn the view back")
                    elif d.startswith("weak") or d.startswith("out of range"):
                        probs.append("the desktop look direction is weak or out of range: " + d)
                    elif d != "ok":
                        unavailable.append("desktop camera direction could not be measured")
                    vv = str(di.get("vertical", ""))
                    if vv.startswith("inverted"):
                        probs.append("on desktop, dragging up looked down (vertical look is inverted)")
                    sim = str(di.get("simultaneous", ""))
                    if sim.startswith("failed"):
                        probs.append("moving while turning the camera or acting does not all work together: " + sim[len("failed: "):])
                    elif sim.startswith("unverified"):
                        unavailable.append(sim)
                    bits.append(f"desktop direction: {d} ({di.get('sensitivity')} degrees/100px); vertical: {vv}; simultaneous: {sim}")
            if probs or bits or unavailable:
                out.append(_check("input_integrity", "Stable, correct input (direction, release, multi-touch)",
                                  "failed" if probs else "unavailable" if unavailable else "passed",
                                  "; ".join(probs or unavailable or bits)))
    inv = [dict(r, viewport=v["name"]) for v in vps for r in v.get("inventory") or []]
    if inv:
        bad = [r for r in inv if not r.get("ok")]
        out.append(_check("inventory", "Declared control outcomes (.nova/controls.json)", "failed" if any(not r.get("unavailable") for r in bad) else "unavailable" if bad else "passed",
                          "; ".join(f"{r['viewport']}: “{r['name']}” — {r['why']}" for r in bad[:6]) if bad else
                          f"{len(inv)} declared outcome(s) observed by NOVA"))
    elif full and br.get("inventory_note"):
        out.append(_check("inventory", "Declared control outcomes (.nova/controls.json)", "warning", br["inventory_note"], mandatory=False))
    wk = br.get("webkit")
    if wk is not None:
        ok = wk.get("ran") and not (wk.get("viewport") or {}).get("page_errors") and not (wk.get("viewport") or {}).get("blank")
        out.append(_check("webkit", "Safari engine (WebKit, emulated)", "passed" if ok else ("warning" if wk.get("ran") else "skipped"),
                          wk.get("reason") or ("loaded without errors" if ok else "; ".join((wk.get("viewport") or {}).get("page_errors") or ["blank page"])),
                          mandatory=False))
    return out


def _design_check(facts: dict) -> dict:
    """Impeccable's deterministic detector on the changed interface files. Advisory: a finding is a tell of a default
    look or a craft problem, not proof the design is wrong (docs/intelligence/DESIGN_INTELLIGENCE.md)."""
    label = "Design detector (Impeccable)"
    df = facts.get("design")
    if df is None and "design" in (facts.get("reused") or []):
        return _check("design", label, "passed", "interface files unchanged since the last check", mandatory=False)
    if not df or not df.get("ran"):
        return _check("design", label, "skipped", (df or {}).get("reason", "the detector did not run"), mandatory=False)
    found = df.get("findings") or []
    if not found:
        return _check("design", label, "passed", f"{df.get('files', 0)} interface file(s), no finding", mandatory=False)
    counts = df.get("counts") or {}
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
    detail = (f"{df.get('total', len(found))} finding(s): " + ", ".join(f"{k} ×{n}" for k, n in top) + " — e.g. " +
              "; ".join(f"{f['file']}:{f.get('line') or '?'} {f.get('name') or f['rule']}" for f in found[:3]))
    return _check("design", label, "warning", detail, mandatory=False)


def summary(verdict: dict) -> str:
    bad_checks = [c for c in verdict["checks"] if c["mandatory"] and c["status"] in ("failed", "missing", "unavailable")]
    bad_crit = [c for c in verdict["criteria"] if c["level"] == "mandatory" and c["status"] in ("failed", "missing")]
    parts = [f"{c['label']}: {c['status']}" for c in bad_checks[:4]] + [f"{c['id']} {c['status']}" for c in bad_crit[:6]]
    if not parts:   # nothing was judged (the verification itself could not run): say why instead of an empty line
        parts = [str(b)[:300] for b in (verdict.get("blockers") or [])[:2]]
    return "; ".join(parts)


def reporting_only(verdict: dict) -> bool:
    """Missing claims/citations and an open todo are bookkeeping. Keep the verdict strict."""
    problems = [c for c in verdict["checks"] if c["mandatory"] and c["status"] in ("failed", "missing", "unavailable")]
    criteria = [c for c in verdict["criteria"] if c["level"] == "mandatory" and c["status"] in ("failed", "missing", "unverified")]
    return bool(problems or criteria) and all(c["id"] == "todos" for c in problems) and all(
        c["status"] == "missing" for c in criteria)


def correction_prompt(verdict: dict, attempt: int, limit: int, shots: list[str], vision: bool) -> str:
    """Specific feedback for one bounded correction in the same session and workspace."""
    lines = [f"NOVA verified your result and it is not accepted yet (automatic correction {attempt} of {limit}). Keep "
             "everything that works, do not repeat research, fix only these problems, then re-check them yourself:"]
    for c in verdict["checks"]:
        if c["mandatory"] and c["status"] in ("failed", "missing"):
            lines.append(f"- {c['label']} — {c['status']}: {c['detail']}")
    for c in verdict["criteria"]:
        if c["level"] == "mandatory" and c["status"] in ("failed", "missing"):
            lines.append(f"- {c['id']} ({c['text'][:160]}) — {c['status']}: {c['why']}")
    if reporting_only(verdict):
        lines[0] = (f"NOVA needs the missing delivery evidence (correction {attempt} of {limit}). "
                    "Inspect the existing changes and recorded checks, reconcile the todo list, and cite real evidence. "
                    "Do not repeat passed checks or change product files just to fix the report. "
                    "If an item is genuinely unfinished, report it honestly.")
        return "\n".join(lines)
    if "source_port" in verdict["failed"]:
        lines.append("Return to the original source entry. Exercise the required behavior in the preview. "
                     "If bundling or conversion prevents byte comparison, report the transformation, parity test and limitation. "
                     "Stop before visual polish.")
    ops = {"mobile_gameplay", "interaction", "workspace", "panels", "orientation", "touch", "input_integrity", "hover", "mobile_reach", "inventory"}
    if any(c["id"] in ops and c["mandatory"] and c["status"] == "failed" for c in verdict["checks"]):
        lines.append("Operability: fix the function, never hide or remove a requested control to pass; a control must do its "
                     "job on desktop and on a phone (tap, portrait). Use the `nova-operability` skill.")
    warn = [c for c in verdict["checks"] if c["id"] in ("design", "accessibility", "three_scene") and c["status"] == "warning"]
    for c in warn:
        lines.append(f"- (advisory) {c['label']}: {c['detail'][:300]} — fix what is a real problem; keep what the brief asks for.")
    if shots:
        lines.append("Screenshots NOVA took of the page: " + ", ".join(f".nova/verify/{s}" for s in shots[:4]) +
                     (" — open them with the read tool to see what is rendered." if vision else "."))
    if any(c["id"] in ("unity_check", "xbox_tests", "unity_web_build") and c["mandatory"] and c["status"] in ("failed", "missing")
           for c in verdict["checks"]):
        lines.append("Unity: fix compiler errors first (they stop every test and build), run `nova-unity check .` until ok; "
                     "NOVA then runs GitHub Actions again. Unity cannot run in your workspace: that is expected and is not "
                     "a reason to report PARTIAL.")
    elif verdict.get("browser_needed") and any(c["id"] in ops | {"browser", "webgl", "gameplay", "gameplay_visibility", "gameplay_states"}
                                               and c["status"] in ("failed", "missing") for c in verdict["checks"]):
        lines.append("Use the `playwright-cli` skill to reproduce the affected behavior on $VELLUR_PREVIEW_URL.")
    lines.append("End with the report, the ## Acceptance section (with exact citations) and the STATUS line.")
    return "\n".join(lines)
