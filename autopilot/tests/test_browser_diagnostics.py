import json
import os
import subprocess
import time

import pytest

from app.visual_critic import CriticConfig, ReviewInput
from tests.test_visual_critic import harness
from tests.test_quality import rn, BROWSER_CHECK, make_task
from tests.test_operability import serve


def test_browser_preflight_and_sparse_workload(rn, tmp_path):
    if not rn.browser_exe() or not (os.path.isdir(os.path.join(rn.node_path(), "playwright-core"))):
        pytest.skip("requires Chromium and Playwright")
    html = """<body data-nova-state="gameplay"><canvas data-nova-ws="1" width="640" height="480"></canvas>
    <script>const g=document.querySelector('canvas').getContext('2d');g.fillStyle='orange';g.fillRect(0,0,640,480);
    function tick(){const t=performance.now();while(performance.now()-t<650){};requestAnimationFrame(tick)}
    requestAnimationFrame(tick);</script>"""
    task = make_task(rn, tmp_path, {"index.html": html})
    from pathlib import Path
    server = serve(Path(task["dir"]) / "repo")
    try:
        opts = {"url": f"http://127.0.0.1:{server.server_port}/", "outdir": str(tmp_path),
                "prefix": "slow", "exe": rn.browser_exe(), "wait_ms": 100,
                "viewports": [{"name": "desktop", "width": 640, "height": 480}]}
        result = subprocess.run([str(BROWSER_CHECK), json.dumps(opts)], capture_output=True, timeout=40,
                                env=dict(os.environ, NODE_PATH=rn.node_path()))
        data = json.loads(result.stdout)
        assert data["preflight"]["raf"]["frames"] > 0
        assert data.get("performance_limited") and not data["ok"], json.dumps(data)
        assert data["viewports"][0]["performance"]["p50_ms"] >= 500
        assert "controls" not in data["viewports"][0]
    finally:
        server.shutdown()


async def test_judge_budget_refusal_and_delivery_are_auditable(harness):
    c, a = harness
    c.configure(1, CriticConfig(enabled=True, target="test:vision", allowed_targets=["test:vision"], budget_usd=0))
    assert (await c.submit(1, ReviewInput(shots=["view.png"])))["status"] == "budget"
    assert c.state(1)["history"][-1]["status"] == "budget"
    c.configure(1, CriticConfig(enabled=True, target="test:vision", allowed_targets=["test:vision"]))
    await c.submit(1, ReviewInput(shots=["view.png"]))
    job = c.jobs[1]
    await job
    assert (await c.findings(1, consumer="checkpoint tool"))["findings"]
    stages = [row["stage"] for row in c.state(1)["history"]]
    assert "assessment" in stages and "delivery" in stages
    assert c.state(1)["history"][-1]["consumer"] == "checkpoint tool"
    a.rev = "changed"
    assert (await c.findings(1))["status"] == "stale"
    await c.close()


def test_slow_diagnostic_is_reused_until_changed_or_forced(rn, tmp_path, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    task = make_task(rn, tmp_path, {"index.html": "<html>scene</html>"})
    calls = []
    def check(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=b'{"ok":false,"performance_limited":true,"error":"slow workload","viewports":[]}',
                               stderr=b"", returncode=0)
    monkeypatch.setattr(rn, "browser_exe", lambda: "/test/chrome")
    monkeypatch.setattr(rn, "_run_group", check)
    spec = {"browser": True}
    first = rn.browser_facts(1, task, spec, os.environ.copy())
    second = rn.browser_facts(1, task, spec, os.environ.copy())
    assert first["unavailable"] and second["diagnostic_reused"] and len(calls) == 1
    rn.browser_facts(1, task, {**spec, "force_browser": True}, os.environ.copy())
    assert len(calls) == 2
    Path(task["dir"], "repo", "index.html").write_text("<html>changed scene</html>")
    rn.browser_facts(1, task, spec, os.environ.copy())
    assert len(calls) == 3
