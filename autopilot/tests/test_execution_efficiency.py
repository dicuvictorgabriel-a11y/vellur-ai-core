"""Focused regressions: no paid models and no engine download required."""
import json
import os
from pathlib import Path
import subprocess
import time

from app import quality as qa
from tests.test_quality import rn, make_task

ROOT = Path(__file__).resolve().parents[2]


def event(command, code=0, output=""):
    return {"type":"tool_use", "part":{"tool":"bash", "state":{"status":"completed",
            "input":{"command":command}, "metadata":{"exit":code}, "output":output}}}


def test_repeated_diagnostics_trigger_recovery_without_stopping_or_extra_model(rn, tmp_path):
    task = make_task(rn, tmp_path, {"index.html":"<html>scene</html>"})
    for i in range(3):
        rn.note_check(task, event(f"node /work/t79/tmp/clickdiag{i}.js"))
    marker = Path(task["dir"], "home/execution-feedback.json")
    note = json.loads(marker.read_text())
    assert "Repeated browser-diagnostic" in note["message"]
    assert "mandatory" in note["message"] and task.get("cancel") is not True
    assert len(task["checks"]) == 3
    # A substantive source change prevents a repeated-unchanged-source signal.
    marker.unlink()
    Path(task["dir"], "repo/index.html").write_text("<html>real correction</html>")
    rn.note_check(task, event("node /work/t79/tmp/clickdiag3.js"))
    assert not marker.exists() and all(c["stale"] for c in task["checks"][:-1])


def test_flaky_pass_is_not_accepted_and_shell_changes_invalidate_old_evidence(rn, tmp_path):
    task = make_task(rn, tmp_path, {"main.py":"x=1"})
    rn.note_check(task, event("python3 -m pytest -q", 1, "FAIL collision"))
    rn.note_check(task, event("python3 -m pytest -q", 0, "passed"))
    assert task["checks"][-1]["unstable"]
    marker = Path(task["dir"], "home/execution-feedback.json")
    assert "do not weaken assertions" in marker.read_text()
    verdict = qa.judge({"criteria":[],"needs":{}}, {}, {
        "tests":{"ran":True,"exit":0,"command":"pytest"}, "unstable_checks":["pytest"]}, "COMPLETE")
    assert next(c for c in verdict["checks"] if c["id"] == "test_stability")["status"] == "unavailable"
    assert verdict["delivery"] == "unverified"
    Path(task["dir"], "repo/main.py").write_text("x=2")
    rn.note_check(task, event("python3 -m pytest -q"))
    assert not task["checks"][-1]["unstable"] and task["checks"][0]["stale"]


def test_same_failure_across_edits_changes_experiment_not_quality(rn, tmp_path):
    task = make_task(rn, tmp_path, {"main.py":"x=0"})
    for i in range(3):
        Path(task["dir"], "repo/main.py").write_text(f"x={i}")
        rn.note_check(task, event("python3 -m pytest -q", 1, f"FAIL collision at {i}.35s"))
    assert "same failure persisted" in Path(task["dir"], "home/execution-feedback.json").read_text()


def test_godot_scene_test_entry_is_executed_and_exit_zero_script_errors_fail(rn, tmp_path, monkeypatch):
    task = make_task(rn, tmp_path, {"project.godot":"config_version=5", "tests/run.tscn":"[gd_scene format=3]"})
    monkeypatch.setattr(rn.shutil, "which", lambda *a, **k: "/bin/nova-godot4")
    calls=[]
    def run(cmd, *a):
        calls.append(cmd)
        return {"exit":0, "output":"SCRIPT ERROR: assertion failed", "command":"godot"}
    monkeypatch.setattr(rn, "_run_check", run)
    result=rn.test_facts(str(Path(task["dir"],"repo")), os.environ.copy())
    assert result["ran"] and result["exit"] == 1 and calls[0][-1] == "res://tests/run.tscn"


def test_twelve_identical_exports_invoke_one_import_and_export_and_invalidate_safely(tmp_path):
    install=tmp_path/"engine"
    (install/"templates").mkdir(parents=True)
    (install/"templates/version.txt").write_text("4.7.2.stable")
    count=tmp_path/"invocations.jsonl"
    editor=install/"godot"
    editor.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys, time
with open(os.environ['COUNT'], 'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')
time.sleep(0.03)
if '--export-release' in sys.argv:
    if pathlib.Path('fail-export').exists(): sys.exit(1)
    p=pathlib.Path(sys.argv[-1])
    for ext in ('.html','.js','.wasm','.pck'): p.with_suffix(ext).write_text('built')
''')
    editor.chmod(0o755)
    project=tmp_path/"project"
    project.mkdir()
    (project/"project.godot").write_text('config_version=5\n[rendering]\nrenderer/rendering_method="gl_compatibility"\n')
    env=dict(os.environ,NOVA_GODOT4_HOME=str(install),XDG_DATA_HOME=str(tmp_path/"xdg"),COUNT=str(count))
    def preview(*args, ok=True):
        r=subprocess.run([str(ROOT/"agent/nova-godot4"),"preview",*args],cwd=project,env=env,capture_output=True,text=True)
        assert (r.returncode==0) == ok, r.stderr
        return r.stdout
    baseline=tmp_path/"baseline-godot4"
    previous=subprocess.run(["git","show","e6ac725:agent/nova-godot4"],cwd=ROOT,text=True,capture_output=True)
    before_seconds=before_calls=None
    if previous.returncode == 0:  # local comparison; shallow CI checkouts need no history or network
        baseline.write_text(previous.stdout)
        start=time.monotonic()
        for _ in range(12):
            subprocess.run(["python3",str(baseline),"preview"],cwd=project,env=env,capture_output=True,check=True)
        before_seconds=time.monotonic()-start
        before_calls=len(count.read_text().splitlines())
    count.write_text("")
    start=time.monotonic()
    preview()
    cold=time.monotonic()-start
    start=time.monotonic()
    for _ in range(11): assert "reused" in preview()
    warm=(time.monotonic()-start)/11
    assert len(count.read_text().splitlines())==2  # 24 invocations before; 2 now, same 12 requests
    (project/"web").mkdir()
    (project/"web/shell.html").write_text("changed shell")
    assert "reused" not in preview()
    out=project/".nova/godot-web"
    (out/"index.wasm").write_text("damaged")
    assert "reused" not in preview()
    assert "reused" not in preview("--force")
    (project/"fail-export").touch()
    preview(ok=False)
    assert not (out/".export-cache.json").exists()
    (project/"fail-export").unlink()
    assert "reused" not in preview()
    print(json.dumps({"fixture":"scripted Godot CLI, not real engine timing","requests":12,
        "before_engine_invocations":before_calls,"after_engine_invocations":2,"before_seconds":before_seconds,
        "after_seconds":cold+11*warm,"cold_seconds":cold,"warm_seconds":warm}))


def test_preview_age_tracks_exported_content_not_unexported_scripts(rn, tmp_path):
    files={f".nova/godot-web/index{ext}":"built" for ext in (".html",".wasm",".js",".pck")}
    task=make_task(rn,tmp_path,{**files,"scripts/world.gd":"old"})
    first=rn.preview_modified(task)
    Path(task["dir"],"repo/scripts/world.gd").write_text("new scene, not exported yet")
    task["preview_stamp"]["checked"]=0
    assert rn.preview_modified(task)==first
    Path(task["dir"],"repo/.nova/godot-web/index.pck").write_text("new build")
    task["preview_stamp"]["checked"]=0
    assert rn.preview_modified(task)>=first
