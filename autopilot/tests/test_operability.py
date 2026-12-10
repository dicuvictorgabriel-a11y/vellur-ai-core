"""Universal operability & functional integrity (docs/intelligence/OPERABILITY.md).

The regression fixtures (tests/fixtures/operability) reproduce the failures of the FORM benchmark: dead buttons,
a click without an outcome, an export that makes no file, a 3D viewport hidden in portrait, panels filling the phone,
mouse-only input, a renderer not resized on rotation, an inspector that cannot collapse, and a stuck input (a pointer
never released), plus one good app.
Each fixture runs through the REAL nova-browser-check (headless Chromium, the options the runner builds) and NOVA's
judge. Skipped only where no browser with playwright-core is installed (CI installs one).
"""
import concurrent.futures
import http.server
import json
import os
import subprocess
import threading
from pathlib import Path

import pytest

from app import quality as qa
from app import workflow as wf
from tests.test_quality import BROWSER_CHECK, _browser_ready, make_task, rn  # noqa: F401  (fixture reused)
from tests.test_workflow import req


FIX = Path(__file__).resolve().parent / "fixtures" / "operability"
DEFECTS = json.loads((FIX / "defects.json").read_text())["fixtures"]
VIEWPORT_APP = {"matrix": "baseline", "viewport": True, "workspace": True, "orientation": True, "touch": True}
OP_IDS = {"interaction", "workspace", "panels", "orientation", "touch", "hover", "mobile_reach", "inventory", "input_integrity"}


def fixture_html(name: str) -> str:
    html = (FIX / "good.html").read_text()
    for marker, text in DEFECTS[name]["replace"].items():
        assert marker in html, (name, marker)
        html = html.replace(marker, text)
    return html


def serve(root: Path):
    handler = lambda *a, **k: Quiet(*a, directory=str(root), **k)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def run_check(rn, tmp_path: Path, name: str, op: dict, controls=None, html=None) -> dict:
    """The runner's own options (browser_opts) against a local static server; returns nova-browser-check's facts."""
    files = {"index.html": fixture_html(name) if html is None else html}
    if controls is not None:
        files[".nova/controls.json"] = json.dumps({"controls": controls})
    t = make_task(rn, tmp_path / name, files)
    opts, note = rn.browser_opts(1, t, {"browser": True, "responsive": True, "operability": op}, rn.browser_exe())
    srv = serve(Path(t["dir"]) / "repo")
    try:
        opts["url"] = f"http://127.0.0.1:{srv.server_address[1]}/"
        opts["wait_ms"] = 1200
        r = subprocess.run([str(BROWSER_CHECK), json.dumps(opts)], capture_output=True, timeout=300,
                           env=dict(os.environ, NODE_PATH=rn.node_path(), TMPDIR=rn.task_tmp(t)))
    finally:
        srv.shutdown()
    data = json.loads(r.stdout or b"{}")
    assert data.get("execution_ok", data.get("ok")), (name, data.get("error"), r.stderr[-800:])
    data.update(ran=True, matrix=[v["name"] for v in opts["viewports"]])
    if note:
        data["inventory_note"] = note
    return data


def verdict(data: dict, op: dict) -> dict:
    w = wf.classify(req("Build a 3D product viewer studio with an inspector panel, material buttons and PNG export."))
    checklist = qa.build_checklist("Build a 3D product viewer studio with an inspector panel, material buttons and PNG export.")
    qa.add_standard_criteria(checklist, wf.operability_criteria(w))
    claims = {c["id"]: {"status": "done", "cites": [{"path": "index.html", "quote": "Export PNG"}], "note": ""}
              for c in checklist["criteria"]}
    cites = [{"id": c["id"], "path": "index.html", "quote": "Export PNG", "exists": True, "found": True}
             for c in checklist["criteria"]]
    facts = {"changed": ["index.html"], "todos": {"recorded": False}, "cites": cites, "reused": [],
             "tests": {"ran": False, "reason": "no tests"}, "browser": data}
    return qa.judge(checklist, claims, facts, "COMPLETE", operability=op)


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    """All fixtures (nine regressions + one safety case), three browsers at a time (about 2.5 minutes on 4 CPUs)."""
    import importlib.util
    from tests.test_quality import RUNNER
    spec = importlib.util.spec_from_file_location("runner_operability", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    os.environ.setdefault("AGENT_WORK", str(tmp_path_factory.mktemp("work")))
    spec.loader.exec_module(mod)
    if not _browser_ready(mod):
        pytest.skip("no headless browser with playwright-core in this environment")
    base = tmp_path_factory.mktemp("op")
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futs = {n: pool.submit(run_check, mod, base, n, VIEWPORT_APP) for n in DEFECTS}
        return {n: f.result() for n, f in futs.items()}


@pytest.mark.xdist_group("operability")
@pytest.mark.parametrize("name", sorted(DEFECTS))
def test_each_fixture_is_rejected_for_exactly_its_defect(results, name):
    v = verdict(results[name], VIEWPORT_APP)
    failed = {c["id"] for c in v["checks"] if c["status"] == "failed" and c["mandatory"]}
    want = set(DEFECTS[name]["expect"])
    allowed = want | set(DEFECTS[name].get("also", []))
    detail = {c["id"]: c["detail"] for c in v["checks"] if c["id"] in OP_IDS}
    assert want <= failed, (name, failed, detail)
    assert failed & OP_IDS <= allowed, (name, failed, detail)
    if want:
        assert v["delivery"] == "failed", (name, detail)
        # the operability acceptance criteria NOVA added are failed by the same evidence, not just the checks
        assert any(c["source"] == "operability" and c["status"] == "failed" for c in v["criteria"]), v["criteria"]
        assert v["correctable"]
    else:
        assert v["delivery"] == "verified", (name, v["failed"], detail)
        assert all(c["status"] == "verified" for c in v["criteria"] if c["source"] == "operability"), v["criteria"]


@pytest.mark.xdist_group("operability")
def test_findings_name_the_broken_control_and_the_cause(results):
    det = lambda n, cid: next(c["detail"] for c in verdict(results[n], VIEWPORT_APP)["checks"] if c["id"] == cid)
    assert "Share link" in det("1-dead-button", "interaction")
    assert "Apply filter" in det("2-click-without-outcome", "interaction")
    assert "Export PNG" in det("3-export-without-file", "interaction") and "no file" in det("3-export-without-file", "interaction")
    assert "mobile" in det("4-viewport-hidden-in-portrait", "workspace")
    assert "mouse" in det("6-mouse-only", "touch") and ".stage:hover" in det("6-mouse-only", "hover")
    assert "resized" in det("7-resize-breaks-on-rotation", "orientation")
    assert "no control collapses them" in det("8-inspector-cannot-collapse", "panels")


@pytest.mark.xdist_group("operability")
def test_destructive_controls_are_never_pressed(results):
    v = verdict(results["10-destructive-control-is-not-pressed"], VIEWPORT_APP)
    check = next(c for c in v["checks"] if c["id"] == "interaction")
    assert check["status"] == "passed" and "not pressed (possibly destructive or external): Delete project" in check["detail"]


@pytest.mark.xdist_group("operability")
def test_the_good_app_really_exports_a_valid_file_and_survives_rotation(results):
    good = results["9-good"]
    desk = next(v for v in good["viewports"] if v["name"] == "desktop")
    mob = next(v for v in good["viewports"] if v["name"] == "mobile")
    export = next(r for r in desk["controls"]["results"] if r["name"] == "Export PNG")
    assert "download" in export["effects"] and export["files"][0]["valid"], export
    assert mob["touch"]["drag"] == "changed" and mob["touch"]["pinch"] == "changed"
    # Input integrity: direction is reversible, the view settles after release, a cancelled gesture recovers,
    # and a single drag still works after a two-finger gesture (docs/intelligence/OPERABILITY.md).
    assert mob["touch"]["drag_back"] == "changed"
    assert mob["touch"]["reversible"] is True, mob["touch"]
    assert mob["touch"]["settle"] == "stable", mob["touch"]
    assert mob["touch"]["cancel"] == "recovered", mob["touch"]
    assert mob["touch"]["after_pinch"] == "ok", mob["touch"]
    assert mob["touch"]["dir_h"] == "ok", mob["touch"]      # a right touch drag turned the view right, not left
    assert mob["touch"]["vertical"] == "ok", mob["touch"]
    # Desktop readback (novaProbe): direction is correct (not just reversible), and movement + camera + action work
    # together. This is what a "changed" pixel verdict cannot see.
    assert desk["input"]["probe"] == "present", desk.get("input")
    assert desk["input"]["direction"] == "ok", desk["input"]
    assert desk["input"]["vertical"] == "ok", desk["input"]
    assert desk["input"]["simultaneous"] == "ok", desk["input"]
    assert mob["orientation"]["ok"] and mob["orientation"]["state_kept"] is not False
    assert mob["panels"]["needed"] is False          # the bottom sheet leaves the workspace visible on the phone
    assert mob["workspace"]["unoccluded"] >= 0.5 and desk["workspace"]["unoccluded"] >= 0.5
    assert good["emulated"] is True          # reported as emulation, never as a physical device


@pytest.mark.xdist_group("operability")
def test_mobile_direction_fails_even_when_a_drag_reverses(results):
    right = next(v for v in results["12-inverted-horizontal"]["viewports"] if v["name"] == "mobile")
    up = next(v for v in results["13-inverted-vertical"]["viewports"] if v["name"] == "mobile")
    assert right["touch"]["reversible"] is True
    assert right["touch"]["dir_h"].startswith("inverted")
    assert up["touch"]["vertical"].startswith("inverted")


def test_declared_controls_are_executed_by_nova(rn, tmp_path):
    """The agent's .nova/controls.json is a list of things to check: NOVA runs each step and judges the outcome."""
    if not _browser_ready(rn):
        pytest.skip("no headless browser with playwright-core in this environment")
    controls = [
        {"name": "Export PNG", "steps": [{"click": "#export"}], "expect": {"download": ".png"}},
        {"name": "Copper", "steps": [{"click": "text=Copper"}], "expect": {"attr": ["text=Copper", "aria-pressed", "true"]}},
        {"name": "Reset view", "steps": [{"fill": ["#exposure", "1.6"]}, {"click": "#reset"}], "expect": {"value": ["#exposure", "1"]}},
        {"name": "Preset persists", "steps": [{"click": "#save"}, {"reload": True}], "expect": {"text": ["#preset", "Preset"]}},
        {"name": "Phone inspector hides", "viewport": "mobile", "steps": [{"tap": "#sheet-toggle"}], "expect": {"workspace": True}},
        {"name": "Claimed but missing", "steps": [{"click": "#save"}], "expect": {"download": ".json"}},
    ]
    good = run_check(rn, tmp_path, "9-good", {"matrix": "baseline"}, controls)
    inv = {r["name"]: r for v in good["viewports"] for r in v.get("inventory") or []}
    assert all(inv[n]["ok"] for n in ("Export PNG", "Copper", "Reset view", "Preset persists", "Phone inspector hides")), inv
    assert not inv["Claimed but missing"]["ok"] and "no file" in inv["Claimed but missing"]["why"]
    v = verdict(good, {"matrix": "baseline"})
    check = next(c for c in v["checks"] if c["id"] == "inventory")
    assert check["status"] == "failed" and check["mandatory"] and "Claimed but missing" in check["detail"]
    broken = run_check(rn, tmp_path / "b", "3-export-without-file", {"matrix": "baseline"}, controls[:1])
    assert not broken["viewports"][0]["inventory"][0]["ok"]


# ── runner and controller wiring (no browser needed) ─────────────────────────────────────────
def test_controls_file_is_validated_and_never_trusted_as_evidence(rn, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".nova").mkdir(parents=True)
    assert rn.read_controls(str(repo)) == ([], "")
    (repo / ".nova" / "controls.json").write_text("{not json")
    assert rn.read_controls(str(repo))[1].endswith("is not valid JSON (JSONDecodeError) and was ignored")
    (repo / ".nova" / "controls.json").write_text(json.dumps({"controls": [
        {"name": "ok", "steps": [{"click": "#a"}], "expect": {"download": ".png"}},
        {"name": "two actions in one step", "steps": [{"click": "#a", "tap": "#b"}], "expect": {"visible": "#x"}},
        {"name": "shell", "steps": [{"exec": "rm -rf /"}], "expect": {"visible": "#x"}},
        {"name": "two expectations", "steps": [], "expect": {"visible": "#x", "hidden": "#y"}},
        {"name": "phone", "viewport": "mobile", "steps": [{"tap": "#t"}], "expect": {"workspace": True}},
        {"name": "odd viewport", "viewport": "watch", "steps": [], "expect": {"url": "#/x"}}]}))
    items, note = rn.read_controls(str(repo))
    assert [i["name"] for i in items] == ["ok", "phone", "odd viewport"] and items[2]["viewport"] == "desktop"
    assert note.startswith("3 entries of .nova/controls.json had an unsupported shape")
    (repo / ".nova" / "controls.json").write_text(json.dumps([{"steps": [], "expect": {"canvas": True}}] * 50))
    assert len(rn.read_controls(str(repo))[0]) == 30


def test_runner_matrix_and_options_follow_the_profile(rn, tmp_path):
    assert [v["name"] for v in rn.browser_matrix("baseline")] == ["desktop", "mobile"]
    full = rn.browser_matrix("full")
    assert [(v["width"], v["height"]) for v in full] == [(1440, 900), (390, 844), (1280, 720), (768, 1024), (844, 390), (320, 568)]
    assert rn.browser_matrix("full", responsive=False) == [rn.VIEWPORTS["desktop"]]
    t = make_task(rn, tmp_path, {"index.html": "<button>x</button>"})
    plain, note = rn.browser_opts(1, t, {"browser": True}, "chrome")
    assert plain["controls"] == ["desktop", "mobile"] and not plain["workspace"] and not plain["touch"] and note == ""
    vp, note = rn.browser_opts(1, t, {"browser": True, "operability": {**VIEWPORT_APP, "matrix": "full"}}, "chrome")
    assert len(vp["viewports"]) == 6 and vp["workspace"] and vp["orientation"] and vp["touch"] and vp["webkit"]
    assert "no .nova/controls.json" in note
    # a changed controls file or profile invalidates a reused browser result
    a = rn.browser_fingerprint(t["dir"] + "/repo", {})
    Path(t["dir"], "repo", ".nova").mkdir(exist_ok=True)
    Path(t["dir"], "repo", ".nova", "controls.json").write_text("[]")
    assert rn.browser_fingerprint(t["dir"] + "/repo", {}) != a
    assert rn.browser_fingerprint(t["dir"] + "/repo", {"operability": VIEWPORT_APP}) != rn.browser_fingerprint(t["dir"] + "/repo", {})


def test_profiles_are_chosen_by_scope_and_backend_tasks_get_none():
    studio = wf.classify(req("Build a Three.js product configurator with an inspector panel."))
    assert studio["operability"] == {"matrix": "full", "viewport": True, "workspace": True, "orientation": True,
                                         "touch": True, "reason": "3D task", "three_diagnostics": True}
    site = wf.classify(req("Create a website for a bakery with a menu and a contact form."))
    assert site["operability"]["matrix"] == "full" and not site["operability"]["workspace"]
    small = wf.classify(req("Make the button on the settings page green instead of blue."))
    assert small["operability"] == {"matrix": "baseline", "viewport": False, "workspace": False, "orientation": False,
                                    "touch": False, "reason": ""}
    editor = wf.classify(req("Fix the zoom slider of the map editor UI so it updates the map."))
    assert editor["operability"]["workspace"] and not editor["operability"]["orientation"]
    for text in ("The /api/export endpoint crashes when the invoice list is empty.", "Add a database migration for invoices"):
        w = wf.classify(req(text))
        assert w["operability"] is None and "nova-operability" not in w["skills"]
        assert "Operability" not in wf.prompt_section(w)


def test_new_visual_apps_get_operability_acceptance_criteria_automatically():
    studio = wf.classify(req("Build a Three.js product configurator with an inspector panel."))
    crit = wf.operability_criteria(studio)
    assert len(crit) == 3 and "portrait" in crit[1]["text"] and "collapsed" in crit[2]["text"]
    assert len(wf.operability_criteria(wf.classify(req("Create a website for a bakery with a menu.")))) == 2
    assert wf.operability_criteria(wf.classify(req("Make the button on the settings page green."))) == []
    assert wf.operability_criteria(wf.classify(req("Fix the crash in the export endpoint"))) == []
    c = qa.build_checklist(req("Build a Three.js product configurator.", acceptance="- Exports GLB"))
    n = len(c["criteria"])
    qa.add_standard_criteria(c, crit)
    qa.add_standard_criteria(c, crit)                        # idempotent
    added = c["criteria"][n:]
    assert [x["id"] for x in added] == [f"C{n + 1}", f"C{n + 2}", f"C{n + 3}"]
    assert all(x["level"] == "mandatory" and x["source"] == "operability" for x in added)
    assert added[2]["needs"] == ["browser", "workspace", "panels", "orientation", "touch", "input_integrity"]
    assert c["needs"]["browser"] and c["needs"]["responsive"] and c["needs"]["interaction"]
    assert "NOVA standard" in qa.prompt_section(c)


def test_spec_and_correction_carry_the_operability_rules():
    spec = qa.verify_spec({"criteria": [], "needs": {}}, {}, False, operability=VIEWPORT_APP)
    assert spec["browser"] and spec["operability"] == VIEWPORT_APP
    assert "operability" not in qa.verify_spec({"criteria": [], "needs": {}}, {}, False)
    v = {"delivery": "failed", "checks": [{"id": "panels", "label": "Panels can be collapsed on the phone", "status": "failed",
                                          "detail": "panels cover the workspace", "mandatory": True}],
         "criteria": [], "blockers": [], "failed": ["panels"], "correctable": True}
    text = qa.correction_prompt(v, 1, 2, [], False)
    assert "never hide or remove a requested control" in text and "nova-operability" in text


def test_missing_operability_evidence_is_never_a_pass():
    """An older agent image (no workspace facts) is reported as skipped, not passed; a browser that could not run makes
    the delivery unverified."""
    old = {"ran": True, "viewports": [{"name": "desktop", "width": 1440, "height": 900, "screenshot": "a.png"},
                                      {"name": "mobile", "width": 390, "height": 844, "screenshot": "b.png"}]}
    v = verdict(old, VIEWPORT_APP)
    st = {c["id"]: c["status"] for c in v["checks"]}
    assert st["workspace"] == "skipped" and st["orientation"] == "skipped"
    gone = verdict({"ran": False, "unavailable": True, "reason": "no browser"}, VIEWPORT_APP)
    assert gone["delivery"] == "unverified" and not gone["correctable"]
    assert {c["status"] for c in gone["criteria"]} == {"unverified"}


@pytest.mark.parametrize("dark", [False, True])
def test_browser_game_checks_playable_state_and_readability(rn, tmp_path, dark):
    if not _browser_ready(rn):
        pytest.skip("needs Chromium with playwright-core")
    html = (FIX / "game-states.html").read_text()
    # Discovery works without a workflow hint or state marker in the title.
    html = html.replace(' data-nova-state="title"', '')
    if dark:
        html = html.replace('<button id="start">Play</button>', '<button id="start" data-nova-start>Enter arena</button>')
        html = html.replace("['#121a24', '#222e40', '#24374f', '#91b5cc']", "['#020202', '#070707', '#111111', '#171717']")
    op = {"matrix": "baseline", "workspace": True}
    controls = [{"name": "Pause from gameplay", "initial_state": "gameplay",
                 "steps": [{"tap": "#pause"}], "expect": {"state": "pause"}, "viewport": "mobile"}]
    data = run_check(rn, tmp_path, "browser-game", op, controls, html=html)
    assert data["profile"] == "game"
    for vp in data["viewports"]:
        assert vp["entry_screenshot"] != vp["screenshot"]
        assert vp["gameplay"]["status"] == "passed"
        assert vp["workspace"]["unoccluded"] >= 0.2
        assert "panels" not in vp
        assert 0 < vp["performance"]["p50_ms"] <= vp["performance"]["p95_ms"]
    mob = next(v for v in data["viewports"] if v["name"] == "mobile")
    assert mob["inventory"][0]["ok"], mob["inventory"]
    result = verdict(data, op)
    assert ("gameplay_visibility" in result["failed"]) == dark
    assert "workspace" not in result["failed"] and "panels" not in result["failed"]


def test_conventional_editor_does_not_get_gameplay_checks(rn, tmp_path):
    if not _browser_ready(rn):
        pytest.skip("needs Chromium with playwright-core")
    html = fixture_html("9-good").replace("Export PNG", "Play recording")
    data = run_check(rn, tmp_path, "editor", {"matrix": "baseline", "workspace": True}, html=html)
    assert data.get("profile") != "game"
    assert next(v for v in data["viewports"] if v["name"] == "mobile").get("panels") is not None


@pytest.mark.parametrize('defect', ['none', 'landscape-controls', 'night-darkness'])
def test_game_rotation_and_lighting_scenarios(rn, tmp_path, defect):
    if not _browser_ready(rn):
        pytest.skip('needs Chromium with playwright-core')
    html = (FIX / 'game-states.html').read_text().replace('>Play</button>', '>Begin the journey</button>')
    html = html.replace('<section id="title"', '''<div id="joystick" data-nova-input="move" style="position:fixed;bottom:15px;left:15px;width:70px;height:70px;background:#888"></div>
<button id="action" data-nova-input="action" style="position:fixed;bottom:15px;right:15px" onclick="this.textContent='Used'">Use</button>
<button id="night" style="position:fixed;bottom:110px" onclick="night=true;draw()">Night</button>
<section id="title"''')
    html = html.replace('  function draw() {', '  let night = false;\n  function draw() {')
    html = html.replace('g.fillStyle = palette[(x + y) % palette.length];',
                        "g.fillStyle = night && " + str(defect == 'night-darkness').lower() + " ? '#020202' : palette[(x + y) % palette.length];")
    if defect == 'night-darkness':
        html = html.replace('<section id="title"', '<div style="position:fixed;top:0;width:100%;height:25vh;background:white;pointer-events:none"></div><section id="title"')
    if defect == 'landscape-controls':
        html = html.replace('</style>', '@media (orientation: landscape) { #joystick,#action { display:none!important } }</style>')
    inventory = [{'name': 'Darkest weather', 'initial_state': 'gameplay', 'steps': [{'click': '#night'}],
                  'expect': {'gameplay_visible': True}, 'viewport': 'mobile'}]
    op = {'matrix': 'baseline', 'workspace': True, 'orientation': True}
    data = run_check(rn, tmp_path, 'game-rotation-' + defect, op, inventory, html)
    mob = next(v for v in data['viewports'] if v['name'] == 'mobile')
    assert bool(mob['orientation']['steps'][0]['missing_controls']) == (defect == 'landscape-controls')
    assert mob['inventory'][0]['ok'] == (defect != 'night-darkness')
    assert (tmp_path / ('game-rotation-' + defect) / 't1' / 'shots' / mob['inventory'][0]['screenshot']).is_file()
    judged = verdict(data, op)
    assert ('orientation' in judged['failed']) == (defect == 'landscape-controls')
    assert ('inventory' in judged['failed']) == (defect == 'night-darkness')


@pytest.mark.parametrize('defect', ['none', 'inverted-look', 'inverted-strafe', 'no-horizontal'])
def test_real_simultaneous_touch_survives_rotation_and_cancellation(rn, tmp_path, defect):
    if not _browser_ready(rn):
        pytest.skip('needs Chromium with playwright-core')
    html = (FIX / 'game-states.html').read_text().replace('<section id="title"', '''
<div data-nova-input="move" id="stick" style="position:fixed;left:15px;bottom:15px;width:70px;height:70px;background:gray;touch-action:none"></div>
<div data-nova-look id="look" style="position:fixed;left:55%;top:20%;width:40%;height:40%;touch-action:none"></div>
<button data-nova-input="action" id="act" style="position:fixed;right:15px;bottom:15px">Act</button>
<section id="title"''')
    html = html.replace('</script>', '''
let x=0, z=0, yaw=0, action=0;
window.novaProbe=()=>({x,z,yaw,pitch:0,action,forwardX:Math.sin(yaw*Math.PI/180),forwardZ:-Math.cos(yaw*Math.PI/180),rightX:Math.cos(yaw*Math.PI/180),rightZ:Math.sin(yaw*Math.PI/180),caps:['look']});
for(const id of ['stick','look']) {
 const el=document.getElementById(id); const pointers=new Map();
 el.onpointerdown=e=>{pointers.set(e.pointerId,[e.clientX,e.clientY]);el.setPointerCapture(e.pointerId)};
 el.onpointermove=e=>{if(!pointers.has(e.pointerId))return; const [px,py]=pointers.get(e.pointerId); if(id==='stick'){x+=e.clientX-px;z+=e.clientY-py}else yaw+=(e.clientX-px)*.2;pointers.set(e.pointerId,[e.clientX,e.clientY])};
 for(const event of ['pointerup','pointercancel','lostpointercapture'])el.addEventListener(event,e=>pointers.delete(e.pointerId));
}
document.getElementById('act').onpointerdown=()=>action++;
</script>''')
    if defect == 'inverted-look':
        html = html.replace('forwardX:Math.sin', 'forwardX:-Math.sin')
    if defect == 'inverted-strafe':
        html = html.replace('x+=e.clientX-px', 'x-=e.clientX-px')
    if defect == 'no-horizontal':
        html = html.replace('x+=e.clientX-px;', '')
    data = run_check(rn, tmp_path, 'simultaneous-game', {'matrix':'baseline','workspace':True,'orientation':True,'touch':True,'gameplay_inputs':True}, html=html)
    mob = next(v for v in data['viewports'] if v['name'] == 'mobile')
    assert mob['mobile_gameplay']['status'] == ('passed' if defect == 'none' else 'failed'), mob['mobile_gameplay']
    assert all(step['input']['status'] == ('passed' if defect == 'none' else 'failed') for step in mob['orientation']['steps']), mob['orientation']


def test_narrative_start_does_not_activate_a_purchase_label(rn, tmp_path):
    if not _browser_ready(rn):
        pytest.skip('needs Chromium with playwright-core')
    html = (FIX / 'game-states.html').read_text().replace('<button id="start">Play</button>',
            '<span id="offer">Begin purchase</span><button id="start" aria-labelledby="offer"></button>')
    html = html.replace("title.hidden = true; pause.hidden = false; draw();", "throw new Error('unsafe action activated');")
    data = run_check(rn, tmp_path, 'dangerous-start', {'matrix':'baseline','gameplay':True,'workspace':True}, html=html)
    for vp in data['viewports']:
        assert vp['gameplay']['status'] == 'unavailable'
        assert not vp['page_errors']
