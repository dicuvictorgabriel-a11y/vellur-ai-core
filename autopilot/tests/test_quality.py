"""NOVA quality gate: checklist, trusted facts, delivery verdict and the bounded correction loop (docs/QUALITY.md).

The regression fixture reproduces the REA benchmark failure (2026-12-03): the agent reports success, the JavaScript
syntax check passes and the page answers HTTP 200, but a mandatory feature is missing and the rendered page was never
inspected. NOVA must refuse that completion claim.
"""
import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app import quality as qa
from tests.test_agent import ADMIN, agents, oc, tool, wait_final  # noqa: F401  (fixture reused)

RUNNER = Path(__file__).resolve().parents[2] / "agent" / "runner.py"
BROWSER_CHECK = Path(__file__).resolve().parents[2] / "agent" / "nova-browser-check"

BENCHMARK = """RING CITY VISUAL ENGINE
Build an original WebGL2 visual engine.
- Audio-reactive bands with beat detection
- Four modes with eased crossfades

Acceptance criteria (the owner checks these):
- Renders the city with WebGL2 in the browser
- Beat detector with an adaptive threshold
- Works on a phone (responsive)

Request NOVA-0007 · Development. Make the change, test it.

Expected output: an original standalone web app"""

SUCCESS_WITHOUT_EVIDENCE = ("Done. Final report:\n\n## STATUS: success\n\nAll phases complete. Known gap: no browser binary, "
                            "WebGL2 render path verified by static review only.")
CITED = ("## Summary\nBuilt it.\n## Acceptance\n"
         "- C1: done — `app/render.js` `getContext('webgl2')`\n- C2: done — `app/audio.js` `adaptiveThreshold`\n"
         "- C3: done — `index.html` `viewport`\n- C4: done — `index.html` `<canvas`\n"
         "- C5: done — `app/audio.js` `detectBeat`\n- C6: done — `app/main.js` `crossfade`\nSTATUS: COMPLETE")


def browser(rendered=True, errors=(), unavailable=False, overflow=False, webgl=True):
    if unavailable:
        return {"ran": False, "unavailable": True, "reason": "no browser is installed in the agent image"}
    vp = lambda name: {"name": name, "status": 200, "page_errors": list(errors), "console_errors": [], "failed_requests": [],
                       "contexts": [{"type": "webgl2", "ok": True}] if webgl else [], "overflow_x": overflow and name == "mobile",
                       "blank": False, "screenshot": f"verify-r1-{name}.png",
                       "canvases": [{"width": 1280, "height": 640, "area": 819200, "colors": 900 if rendered else 1,
                                     "std": 40 if rendered else 0, "rendered": rendered}],
                       "interactions": {"clicked": 2, "errors": []} if name == "desktop" else None, "axe": []}
    return {"ran": True, "ok": True, "preview": "static", "webgl2": {"supported": True}, "browser": {"version": "159"},
            "viewports": [vp("desktop"), vp("mobile")]}


# ── checklist and parsing ──────────────────────────────────────────────────────────────────────
def test_checklist_comes_from_the_request_without_a_model_call():
    c = qa.build_checklist(BENCHMARK)
    texts = [(x["id"], x["source"], x["level"]) for x in c["criteria"]]
    assert texts[:4] == [("C1", "acceptance", "mandatory"), ("C2", "acceptance", "mandatory"),
                         ("C3", "acceptance", "mandatory"), ("C4", "expected", "mandatory")]
    assert [x["text"] for x in c["criteria"][4:]] == ["Audio-reactive bands with beat detection", "Four modes with eased crossfades"]
    assert c["needs"]["browser"] and c["needs"]["webgl"] and c["needs"]["responsive"]
    assert "webgl" in c["criteria"][0]["needs"] and "responsive" in c["criteria"][2]["needs"]
    # NOVA's own profile brief is not a requirement; optional and conditional wording is respected
    assert not any("Make the change" in x["text"] for x in c["criteria"])
    c2 = qa.build_checklist("Fix the login page.\n- Optional: dark mode\n- If the API is down, show a banner\n- Add tests")
    assert [x["level"] for x in c2["criteria"]] == ["optional", "conditional", "mandatory"]
    # a request without any list still has one mandatory criterion
    c3 = qa.build_checklist("Make the hero section calmer")
    assert c3["criteria"] == [{"id": "C1", "text": "Make the hero section calmer", "level": "mandatory", "source": "request", "needs": []}]
    # a revision becomes a mandatory criterion of the same checklist
    qa.add_criterion(c3, "Optional: use a darker background")
    assert c3["criteria"][-1]["id"] == "R1" and c3["criteria"][-1]["level"] == "mandatory"


def test_acceptance_section_is_parsed_with_citations():
    claims = qa.parse_acceptance("## Acceptance\n- C1: done — `app/render.js` `getContext('webgl2')`\n"
                                 "- **C2**: done — app/audio.js (detectBeat)\n- C3: not done — no time\n- C4: n/a — no audio\n")
    assert claims["C1"] == {"status": "done", "cites": [{"path": "app/render.js", "quote": "getContext('webgl2')"}],
                            "note": "app/render.js getContext('webgl2')"}
    assert claims["C2"]["cites"] == [{"path": "app/audio.js", "quote": "detectBeat"}]
    assert claims["C3"]["status"] == "not done" and claims["C4"]["status"] == "n/a"
    assert qa.parse_acceptance(SUCCESS_WITHOUT_EVIDENCE) == {}


# ── the verdict ────────────────────────────────────────────────────────────────────────────────
def facts(**kw):
    base = {"changed": ["index.html", "app/main.js"], "todos": {"recorded": False, "open": []},
            "syntax": {"files": 2, "results": [{"command": "node --check app/main.js", "exit": 0, "output": ""}]},
            "tests": {"kind": "", "ran": False, "reason": "the project declares no tests"}, "cites": [], "reused": []}
    base.update(kw)
    return base


@pytest.mark.parametrize("exit_code,expected", [(None, "unverified"), (-9, "unverified"), (1, "failed")])
def test_test_runner_failure_is_distinct_from_a_failed_product_check(exit_code, expected):
    observed = {"ran": True, "exit": exit_code, "command": "pytest", "output": "test runner stopped"}
    v = qa.judge({}, {}, facts(changed=[], tests=observed), "COMPLETE")
    assert v["delivery"] == expected
    assert v["correctable"] is (expected == "failed")


def test_regression_success_claim_with_passing_syntax_and_http_is_rejected():
    """The REA benchmark: success claimed, node --check passes, HTTP 200, no evidence, feature missing, no browser look."""
    c = qa.build_checklist(BENCHMARK)
    claims = qa.parse_acceptance(SUCCESS_WITHOUT_EVIDENCE)
    v = qa.judge(c, claims, facts(browser=None), "COMPLETE")
    assert v["delivery"] == "failed" and v["correctable"]
    status = {x["id"]: x["status"] for x in v["checks"]}
    assert status["syntax"] == "passed" and status["browser"] == "missing"
    assert all(x["status"] == "missing" for x in v["criteria"] if x["level"] == "mandatory")
    # the same with a browser that saw an empty canvas: the WebGL criterion fails even with a citation
    claims = qa.parse_acceptance(CITED)
    cites = [{"id": cid, **cc, "exists": True, "found": True} for cid, cl in claims.items() for cc in cl["cites"]]
    v = qa.judge(c, claims, facts(browser=browser(rendered=False), cites=cites), "COMPLETE")
    assert v["delivery"] == "failed" and "webgl" in v["failed"] and "C1" in v["failed"]
    crit = {x["id"]: x for x in v["criteria"]}
    assert "NOVA's check failed: webgl" in crit["C1"]["why"] and crit["C2"]["status"] == "evidenced"


def test_cited_evidence_must_exist_and_checks_must_pass():
    c = qa.build_checklist(BENCHMARK)
    claims = qa.parse_acceptance(CITED)
    cites = [{"id": cid, **cc, "exists": True, "found": cid != "C5"} for cid, cl in claims.items() for cc in cl["cites"]]
    v = qa.judge(c, claims, facts(browser=browser(), cites=cites), "COMPLETE")
    crit = {x["id"]: x for x in v["criteria"]}
    assert crit["C5"]["status"] == "missing" and "does not contain “detectBeat”" in crit["C5"]["why"]
    assert crit["C1"]["status"] == "verified" and v["delivery"] == "failed"
    cites = [{**x, "found": True} for x in cites]
    v = qa.judge(c, claims, facts(browser=browser(), cites=cites), "COMPLETE")
    assert v["delivery"] == "verified" and not v["failed"]
    assert {x["id"] for x in v["checks"]} >= {"syntax", "browser", "screenshots", "webgl", "responsive", "interaction"}


def test_infrastructure_preview_is_not_required_to_have_a_webgl_canvas():
    """NOVA-0063: the request talks about WebGL/canvas, but the deliverable is infrastructure proven by the project's
    tests; its preview is NOVA's own shell (the dashboard), which has no canvas. Demanding WebGL there failed a page
    that is correctly not a viewport. Rendering/responsive/interaction still run, so a broken preview is still caught."""
    c = {"criteria": [], "needs": {"browser": True, "webgl": True, "responsive": True, "interaction": True}}
    b = browser(webgl=False)                            # the dashboard: no WebGL context, but rendered
    infra = qa.judge(c, {}, facts(browser=b), "COMPLETE", operability={"infrastructure": True, "viewport": False})
    ids = {x["id"] for x in infra["checks"]}
    assert "webgl" not in ids and "webgl" not in infra["failed"]
    assert {"browser", "responsive", "interaction"} <= ids
    # control: a real visual page with the same (missing) WebGL still fails, unchanged
    other = qa.judge(c, {}, facts(browser=b), "COMPLETE")
    assert {x["id"]: x["status"] for x in other["checks"]}["webgl"] == "failed"


def test_unavailable_browser_is_unverified_never_complete_and_not_the_agents_fault():
    c = qa.build_checklist(BENCHMARK)
    claims = qa.parse_acceptance(CITED)
    cites = [{"id": cid, **cc, "exists": True, "found": True} for cid, cl in claims.items() for cc in cl["cites"]]
    v = qa.judge(c, claims, facts(browser=browser(unavailable=True), cites=cites), "COMPLETE")
    # C1/C3 depend on the browser check, which could not run: their claims cannot be verified (a blocker, not a
    # correction: the agent cannot install a browser)
    st = {c["id"]: c["status"] for c in v["criteria"]}
    assert v["delivery"] == "unverified" and st["C1"] == st["C3"] == "unverified" and not v["correctable"]
    plain = qa.build_checklist("Update the landing page copy\n- Change the headline")
    claims = {"C1": {"status": "done", "cites": [{"path": "index.html", "quote": "New"}], "note": ""}}
    v = qa.judge(plain, claims, facts(browser=browser(unavailable=True), cites=[{"id": "C1", "path": "index.html", "quote": "New",
                                                                                 "exists": True, "found": True}]), "COMPLETE")
    assert v["delivery"] == "unverified" and not v["correctable"] and "no browser" in v["blockers"][0]


def test_open_todos_failed_tests_and_mandatory_na_fail_the_delivery():
    c = qa.build_checklist("Add an API\n- endpoint /health")
    ok = {"C1": {"status": "done", "cites": [{"path": "app.py", "quote": "health"}], "note": ""}}
    cites = [{"id": "C1", "path": "app.py", "quote": "health", "exists": True, "found": True}]
    base = dict(changed=["app.py"], cites=cites)
    assert qa.judge(c, ok, facts(**base), "COMPLETE")["delivery"] == "verified"
    v = qa.judge(c, ok, facts(**base, todos={"recorded": True, "total": 2, "open": [{"content": "write tests", "status": "pending"}]}), "COMPLETE")
    assert v["delivery"] == "failed" and "write tests" in v["checks"][0]["detail"]
    v = qa.judge(c, ok, facts(**base, tests={"kind": "pytest", "ran": True, "command": "python3 -m pytest", "exit": 1, "output": "1 failed"}), "COMPLETE")
    assert v["delivery"] == "failed" and "tests" in v["failed"]
    na = {"C1": {"status": "n/a", "cites": [], "note": "not needed"}}
    assert qa.judge(c, na, facts(**base), "COMPLETE")["delivery"] == "failed"
    # the agent itself says PARTIAL: verdict shown, but no automatic correction
    assert qa.judge(c, {}, facts(**base), "PARTIAL")["correctable"] is False


def test_correction_prompt_is_specific_and_points_at_nova_screenshots():
    c = qa.build_checklist(BENCHMARK)
    v = qa.judge(c, {}, facts(browser=browser(rendered=False)), "COMPLETE")
    text = qa.correction_prompt(v, 1, 2, ["verify-r1-desktop.png"], vision=True)
    assert "automatic correction 1 of 2" in text and "WebGL rendering — failed" in text
    assert ".nova/verify/verify-r1-desktop.png" in text and "read tool" in text and "do not repeat research" in text


# ── AgentManager integration: gate after each run, bounded corrections ────────────────────────
def run_with(text, cmd="node --check app/main.js"):
    return [oc("step_start"), tool(cmd), oc("text", text=text), oc("step_finish", reason="stop")]


async def test_unsupported_success_is_rejected_then_corrected_once_in_the_same_session(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True)
    runner.runs = [run_with(SUCCESS_WITHOUT_EVIDENCE), run_with(CITED)]
    runner.verify_facts = lambda spec: {"browser": browser(rendered=runner.run >= 2)}
    tid = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    t = await wait_final(mgr, tid)
    assert "## Acceptance checklist (NOVA verifies it after your run)" in runner.meta["prompt"]
    assert "C1 (mandatory): Renders the city with WebGL2 in the browser" in runner.meta["prompt"]
    assert runner.verify_specs[0]["browser"] is True
    # exactly one correction, sent in the same session with NOVA's specific findings
    assert len(runner.messages) == 1 and t["runs"] == 2
    fix = runner.messages[0]["prompt"]
    assert fix.startswith("NOVA verified your result and it is not accepted yet (automatic correction 1 of 2)")
    assert "WebGL rendering — failed" in fix and "C2 (Beat detector" in fix
    assert t["outcome"] == "completed" and t["report"]["quality"]["delivery"] == "verified"
    assert any(e["id"] == "webgl" and e["detail"] for e in t["report"]["quality"]["evidence"])
    q = mgr.quality_view(tid)
    assert q["attempts"] == 1 and [h["delivery"] for h in q["history"]] == ["failed", "verified"]
    assert {c["id"]: c["status"] for c in q["criteria"]}["C1"] == "verified"
    kinds = [e["kind"] for e in mgr.events(tid)]
    assert kinds.count("verification") == 2
    detail = (await admin.get(f"/autopilot/api/agent/tasks/{tid}", headers=ADMIN)).json()
    assert detail["quality"]["delivery"] == "verified" and detail["quality"]["limit"] == 2


async def test_corrections_stop_at_the_limit_and_never_report_success(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True)
    runner.runs = [run_with(SUCCESS_WITHOUT_EVIDENCE)]
    runner.verify_facts = lambda spec: {"browser": browser(rendered=False)}
    tid = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    t = await wait_final(mgr, tid)
    assert len(runner.messages) == 2 and t["runs"] == 3          # default limit: two automatic corrections
    assert t["outcome"] == "needs_attention" and "NOVA's verification failed" in t["report"]["why"]
    assert any("limit of 2 automatic correction(s) is reached" in e["data"].get("text", "") for e in mgr.events(tid) if e["kind"] == "notice")
    ctrl.settings.update({"agent_quality_corrections": 0})
    runner.events, runner.run, runner.messages = [], 0, []
    tid2 = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    t2 = await wait_final(mgr, tid2)
    assert runner.messages == [] and t2["outcome"] == "needs_attention"


async def test_incomplete_delivery_report_gets_one_focused_correction(agents):
    _, _, mgr, runner, _, _ = agents(quality=True)
    runner.runs = [run_with("STATUS: COMPLETE")]
    runner.verify_facts = lambda spec: {}
    tid = (await mgr.create("Add a health endpoint to app.py", "vellur-coder"))["id"]
    task = await wait_final(mgr, tid)
    assert task["outcome"] == "needs_attention" and task["runs"] == 2
    assert len(runner.messages) == 1
    prompt = runner.messages[0]["prompt"]
    assert prompt.startswith("NOVA needs the missing delivery evidence")
    assert "Do not repeat passed checks" in prompt and "playwright-cli" not in prompt
    assert mgr.quality_view(tid)["criteria"][0]["status"] == "missing"


async def test_same_failure_and_same_workspace_stops_a_second_correction(agents):
    _, _, mgr, runner, _, _ = agents(quality=True)
    runner.runs = [run_with(SUCCESS_WITHOUT_EVIDENCE)]
    runner.verify_facts = lambda spec: {"browser": browser(rendered=False), "fingerprints": {"tests": "same-workspace"}}
    tid = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    t = await wait_final(mgr, tid)
    assert len(runner.messages) == 1 and t["outcome"] == "needs_attention"
    assert any("verification failures unchanged" in e["data"].get("text", "") for e in mgr.events(tid))


async def test_task_profile_overrides_product_detection_without_skipping_checks(agents):
    _, _, mgr, runner, _, _ = agents(quality=True)
    runner.runs = [run_with("STATUS: PARTIAL")]
    tid = (await mgr.create("Revise the preview", "vellur-coder"))["id"]
    await wait_final(mgr, tid)
    assert mgr.set_verification_profile(tid, "game")["verification_profile"] == "game"
    specs = []
    runner.verify_facts = lambda spec: specs.append(spec) or {"browser": browser(webgl=False)}
    report = {"outcome": "completed", "final_text": "STATUS: COMPLETE", "claim": "COMPLETE", "why": ""}
    await mgr._verify(tid, 2, report)
    assert specs[0]["browser"] and specs[0]["tests"] and specs[0]["syntax"]
    assert specs[0]["operability"]["verification_profile"] == "game"
    assert any("gameplay" in b.lower() for b in mgr.quality_view(tid)["blockers"])


async def test_no_correction_when_the_request_budget_is_used_or_the_browser_is_missing(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True)
    runner.runs = [run_with(SUCCESS_WITHOUT_EVIDENCE)]
    runner.verify_facts = lambda spec: {"browser": browser(rendered=False)}
    tid = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    mgr.set_quality_budget(tid, 0.5)
    ctrl.db.x("INSERT INTO usage(ts,month,role,target,provider,model,ok,cost_usd,cost_source,tag) VALUES(0,'x','r','t','p','m',1,0.75,'estimate',?)", (f"task:{tid}",))
    t = await wait_final(mgr, tid)
    assert runner.messages == [] and t["outcome"] == "needs_attention"
    assert any("budget ($0.50) is used up" in e["data"].get("text", "") for e in mgr.events(tid) if e["kind"] == "notice")
    # infrastructure blocker: the claim cannot be verified, the agent is not asked to "fix" it, never completed
    runner.events, runner.run = [], 0
    runner.runs = [run_with("## Acceptance\n- C1: done — `index.html` `Welcome`\nSTATUS: COMPLETE")]
    runner.verify_facts = lambda spec: {"browser": browser(unavailable=True), "changed": ["index.html"]}
    tid2 = (await mgr.create("Update the landing page headline", "vellur-coder"))["id"]
    t2 = await wait_final(mgr, tid2)
    assert runner.messages == [] and t2["outcome"] == "unverified" and "no browser" in t2["report"]["why"]


async def test_verification_reuses_unchanged_passed_checks_and_revisions_extend_the_checklist(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True)
    runner.runs = [run_with("## Acceptance\n- C1: done — `app.py` `health`\nSTATUS: COMPLETE")]
    runner.verify_facts = lambda spec: ({"fingerprints": {"tests": "fp1"}, "tests": {"kind": "pytest", "ran": True, "command": "pytest", "exit": 0}}
                                        if not spec["previous"] else {"fingerprints": {"tests": "fp1"}, "reused": ["tests"]})
    tid = (await mgr.create("Add a health endpoint to app.py", "vellur-coder"))["id"]
    t = await wait_final(mgr, tid)
    assert t["outcome"] == "completed"
    await mgr.message(tid, "Revision requested by the owner: also return the version", requirement="also return the version")
    t = await wait_final(mgr, tid)
    assert runner.verify_specs[1]["previous"] == {"tests": {"fingerprint": "fp1", "passed": True}}
    assert "R1 (mandatory): also return the version" in runner.messages[0]["prompt"]
    q = mgr.quality_view(tid)
    tests = next(c for c in q["checks"] if c["id"] == "tests")
    assert tests["status"] == "passed"                        # the earlier result was carried over, not re-run
    assert {c["id"]: c["status"] for c in q["criteria"]}["R1"] == "missing"     # the agent did not report it
    assert t["outcome"] == "needs_attention"


async def test_gate_can_be_turned_off(agents):
    ctrl, router, mgr, runner, gh, admin = agents(quality=False)
    runner.runs = [run_with(SUCCESS_WITHOUT_EVIDENCE)]
    tid = (await mgr.create(BENCHMARK, "vellur-coder"))["id"]
    t = await wait_final(mgr, tid)
    assert t["outcome"] == "completed" and not getattr(runner, "verify_specs", None) and mgr.quality(tid) == {}


# ── runner facts (real runner code, no model) ──────────────────────────────────────────────────
@pytest.fixture
def rn(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORK", str(tmp_path / "work"))
    spec = importlib.util.spec_from_file_location("runner_quality", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_task(rn, tmp_path, files):
    d = tmp_path / "t1"
    repo = d / "repo"
    repo.mkdir(parents=True)
    (d / "home").mkdir()
    rn.initialize_repo(str(repo))
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return {"dir": str(d), "run": 1, "state": "done", "meta": {}}


def test_runner_checks_citations_todos_syntax_and_tests(rn, tmp_path):
    t = make_task(rn, tmp_path, {"app/main.js": "export function detectBeat(x) { return x > 1 }\n",
                                 "bad.js": "function (\n", "tests/test_ok.py": "def test_ok():\n    assert True\n"})
    with open(os.path.join(t["dir"], "events.jsonl"), "w") as f:
        f.write(json.dumps({"type": "tool_use", "part": {"tool": "todowrite", "state": {"input": {"todos": [
            {"content": "Write index.html", "status": "completed"}, {"content": "Beat detection", "status": "in_progress"}]}}}}) + "\n")
    out = rn.verify_task(1, t, {"cites": [{"id": "C1", "path": "app/main.js", "quote": "detectBeat"},
                                          {"id": "C2", "path": "app/main.js", "quote": "crossfade"},
                                          {"id": "C3", "path": "../../etc/passwd", "quote": "root"}], "browser": False})
    assert [(c["exists"], c["found"]) for c in out["cites"]] == [(True, True), (True, False), (False, None)]
    assert out["todos"] == {"recorded": True, "total": 2, "open": [{"content": "Beat detection", "status": "in_progress"}]}
    exits = {r["command"]: r["exit"] for r in out["syntax"]["results"]}
    assert exits["node --check app/main.js"] == 0 and exits["node --check bad.js"] != 0
    if subprocess.run([sys.executable, "-c", "import pytest"]).returncode == 0 and shutil.which("python3"):
        assert out["tests"]["kind"] == "pytest"
    assert "tests" in out["fingerprints"]
    again = rn.verify_task(1, t, {"browser": False, "previous": {"tests": {"fingerprint": out["fingerprints"]["tests"], "passed": True}}})
    assert again["reused"] == ["tests"] and "tests" not in again


def test_runner_reports_a_missing_browser_as_unavailable(rn, tmp_path, monkeypatch):
    t = make_task(rn, tmp_path, {"index.html": "<canvas></canvas>"})
    monkeypatch.setattr(rn, "browser_exe", lambda: "")
    out = rn.browser_facts(1, t, {}, {})
    assert out == {"ran": False, "preview": "static", "unavailable": True, "reason": "no browser is installed in the agent image"}
    t2 = make_task(rn, tmp_path / "x", {"README.md": "no page"})
    assert rn.browser_facts(1, t2, {}, {})["preview"] == "none"


def _browser_ready(rn):
    if not rn.browser_exe() or not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "try{require('playwright-core')}catch(e){require('playwright')}"],
                          env=dict(os.environ, NODE_PATH=rn.node_path()),
                          capture_output=True).returncode == 0


GL_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>gl</title><body style="margin:0">
<canvas id="c" style="width:100vw;height:80vh;display:block"></canvas><script>
const c=document.getElementById('c'),g=c.getContext('webgl2');c.width=c.clientWidth;c.height=c.clientHeight;
DRAW</script></body></html>"""


def test_real_browser_sees_webgl2_pixels_and_an_empty_canvas(rn, tmp_path):
    """Real headless Chromium through nova-browser-check (skipped where no browser/playwright-core is installed)."""
    if not _browser_ready(rn):
        pytest.skip("no headless browser with playwright-core in this environment")
    os.environ["NOVA_BROWSER_CHECK"] = str(BROWSER_CHECK)
    rn.BROWSER_CHECK = str(BROWSER_CHECK)
    import http.server
    import threading
    results = {}
    for name, draw in (("drawn", "function f(t){g.clearColor(0,0,0,1);g.clear(g.COLOR_BUFFER_BIT);g.enable(g.SCISSOR_TEST);"
                                 "for(let i=0;i<6;i++){g.scissor(i*c.width/6,0,c.width/6,c.height);g.clearColor(i/6,0.4,1-i/6,1);"
                                 "g.clear(g.COLOR_BUFFER_BIT)}g.disable(g.SCISSOR_TEST);requestAnimationFrame(f)}requestAnimationFrame(f)"),
                       ("empty", "/* context created, nothing ever drawn */")):
        root = tmp_path / name
        root.mkdir()
        (root / "index.html").write_text(GL_PAGE.replace("DRAW", draw))
        handler = lambda *a, r=str(root), **k: http.server.SimpleHTTPRequestHandler(*a, directory=r, **k)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        out = subprocess.run([str(BROWSER_CHECK), json.dumps({
            "url": f"http://127.0.0.1:{srv.server_address[1]}/", "outdir": str(root), "prefix": "v", "exe": rn.browser_exe(),
            "interact": True, "axe": rn.axe_path(), "wait_ms": 1200,
            "viewports": [{"name": "desktop", "width": 1280, "height": 800}, {"name": "mobile", "width": 390, "height": 844}]})],
            capture_output=True, timeout=120, env=dict(os.environ, NODE_PATH=rn.node_path()))
        srv.shutdown()
        results[name] = json.loads(out.stdout)
        assert (root / "v-desktop.png").stat().st_size > 1000 and (root / "v-mobile.png").exists()
    drawn, empty = results["drawn"], results["empty"]
    assert drawn["webgl2"]["supported"] is True
    assert all(c["rendered"] for v in drawn["viewports"] for c in v["canvases"])
    assert not any(c["rendered"] for v in empty["viewports"] for c in v["canvases"])
    assert all({"type": "webgl2", "ok": True} in v["contexts"] for v in drawn["viewports"] + empty["viewports"])
    c = qa.build_checklist("Draw a WebGL2 canvas")
    claims = {"C1": {"status": "done", "cites": [{"path": "index.html", "quote": "webgl2"}], "note": ""}}
    cites = [{"id": "C1", "path": "index.html", "quote": "webgl2", "exists": True, "found": True}]
    ok = qa.judge(c, claims, facts(browser=drawn, cites=cites, changed=["index.html"]), "COMPLETE")
    assert ok["delivery"] == "verified", (ok["failed"], ok["checks"])
    assert qa.judge(c, claims, facts(browser=empty, cites=cites, changed=["index.html"]), "COMPLETE")["delivery"] == "failed"


def test_lighting_transition_coverage_and_unavailable_samples():
    op = {'visual_states': True}
    data = browser()
    data['profile'] = 'game'
    for v in data['viewports']:
        v['gameplay'] = {'status': 'passed', 'visual': {'status': 'passed'}}
    def judged():
        return qa.judge(qa.build_checklist('Build a browser game'), {}, facts(browser=data), 'COMPLETE', operability=op)
    assert 'gameplay_states' in judged()['failed']
    for v in data['viewports']:
        v['inventory'] = [{'viewport': v['name'], 'name': name, 'ok': True, 'why': 'measured',
                           'visual': {'status': 'passed'}} for name in ['night', 'storm']]
    assert 'gameplay_states' not in judged()['failed']
    data['viewports'][0]['inventory'][0].update(ok=False, unavailable=True, why='capture unavailable')
    checks = {c['id']: c for c in judged()['checks']}
    assert checks['inventory']['status'] == 'unavailable'


def test_browser_evidence_is_invalidated_by_a_verifier_update(rn, tmp_path, monkeypatch):
    task = make_task(rn, tmp_path, {"index.html": "<canvas></canvas>"})
    checker = tmp_path / "checker.js"
    checker.write_text("version one")
    monkeypatch.setattr(rn, "BROWSER_CHECK", str(checker))
    first = rn.browser_fingerprint(task["dir"] + "/repo", {})
    assert rn.browser_fingerprint(task["dir"] + "/repo", {}) == first
    checker.write_text("version two with gameplay rotation checks")
    assert rn.browser_fingerprint(task["dir"] + "/repo", {}) != first
