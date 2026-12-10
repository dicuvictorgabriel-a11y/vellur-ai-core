import asyncio
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import threading
import time

import httpx
import pytest
from PIL import Image

from app.visual_critic import CriticConfig
from tests.test_agent import agents, wait_final
from tests.test_quality import rn, make_task
from tests.test_visual_critic import harness


def test_capture_routes_only_tool_evidence_inside_workspace(rn, tmp_path):
    task = make_task(rn, tmp_path, {"index.html": "<html>scene</html>"})
    temp = Path(rn.task_tmp(task))
    png = temp / "gameplay.png"
    Image.new("RGB", (32, 32), "black").save(png)
    result = rn.route_critic_capture(task, str(png))
    assert result["revision"] == rn.fingerprint(str(Path(task["dir"]) / "repo"))
    assert Path(task["dir"], "shots", result["name"]).read_bytes() == png.read_bytes()
    outside = tmp_path / "outside.png"
    outside.write_bytes(png.read_bytes())
    for bad in (outside, temp / "link.png"):
        if bad.name == "link.png":
            bad.symlink_to(outside)
        with pytest.raises(ValueError):
            rn.route_critic_capture(task, str(bad))
    private = Path(task["dir"], "repo", ".vellur", "original.png")
    private.parent.mkdir()
    private.write_bytes(png.read_bytes())
    with pytest.raises(ValueError):
        rn.route_critic_capture(task, str(private))


async def test_source_bound_capture_rejects_stale_assessment(harness):
    critic, agent = harness
    critic.configure(1, CriticConfig(enabled=True, target="test:vision", allowed_targets=["test:vision"]))
    from app.visual_critic import ReviewInput
    assert (await critic.submit(1, ReviewInput(shots=["view.png"], revision="old")))["status"] == "stale"
    assert agent.router.calls == 0


async def test_native_opencode_capture_feedback_correction(agents, tmp_path, monkeypatch, rn):
    """Real OpenCode, runner, Chromium, controller and router. Model responses are scripted, never paid."""
    binary = os.environ.get("OPENCODE_BIN", "")
    if not binary or not Path(binary).exists():
        pytest.skip("set OPENCODE_BIN for native lifecycle integration")
    from http.server import ThreadingHTTPServer
    import uvicorn
    import sys
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "dev"))
    from workflow_e2e import ScriptedModel, free_port, text_of, call
    from app.api import build_admin
    controller_port, runner_port, model_port = free_port(), free_port(), free_port()
    ctrl, router, manager, _, github, admin = agents()
    monkeypatch.setattr(manager, "poll", 0.05)
    await manager.runner.aclose()
    manager.runner = httpx.AsyncClient(base_url=f"http://127.0.0.1:{runner_port}",
        headers={"X-Runner-Secret": ctrl.env.agent_runner_secret}, transport=httpx.AsyncHTTPTransport())
    object.__setattr__(ctrl.env, "agent_proxy_url", f"http://127.0.0.1:{model_port}/v1")
    work = tmp_path / "work"
    share = root / "agent"
    pw = "/tmp/ascension-npm/lib/node_modules/playwright-core"
    if not Path(pw).exists():
        pytest.skip("local integration requires Playwright installation")
    capture = tmp_path / "capture.cjs"
    capture.write_text("""
const {chromium}=require(process.argv[2]);
(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox'],env:{...process.env,TMPDIR:'/tmp'}});
const p=await b.newPage({viewport:{width:320,height:240}});
await p.goto(process.argv[3]);await p.screenshot({path:process.argv[4]});await b.close();
console.log(process.argv[4]);})().catch(e=>{console.error(e);process.exit(1)});
""")
    class Primary(ScriptedModel):
        received = False
        review_available = False
        received_alternative = False
        def decide(self, body):
            if not body.get("tools"):
                return {"text": "Controlled visual task"}
            system = "\n".join(text_of(m.get("content")) for m in body["messages"] if m.get("role") == "system")
            calls = [c for m in body["messages"] if m.get("role") == "assistant" for c in m.get("tool_calls", [])]
            n = len(calls)
            scene = str(work / "t1/repo/index.html")
            if n == 0:
                return {"tool": "write", "args": {"filePath": scene, "content": "<html><body style='margin:0;background:#000;color:#000'>Exit</body></html>"}}
            if n == 1:
                return {"tool": "bash", "args": {"description": "Capture current scene",
                    "command": f'node "{capture}" "{pw}" "$VELLUR_PREVIEW_URL" "$TMPDIR/before.png"'}}
            self.review_available = self.review_available or "NOVA visual review" in system
            if n == 2:
                rn.record_verification_limit({"dir":str(work/"t1")},
                    {"reason":"Controlled unavailable locator fixture", "classification":"verification_unavailable"})
                return {"tool":"read", "args":{"filePath":"/usr/local/bin/nova-browser-check", "offset":400}}
            if self.review_available and not self.received:
                self.received = True
                return {"tool": "edit", "args": {"filePath": scene, "oldString": "background:#000", "newString": "background:#fff"}}
            tools = "\n".join(text_of(m.get("content")) for m in body["messages"] if m.get("role") == "tool")
            self.received_alternative = self.received_alternative or "verification_unavailable" in tools
            if "background:#fff" in tools or self.received:
                return {"text": "STATUS: COMPLETE"}
            if n < 7:
                return {"tool": "bash", "args": {"description": "Check scene",
                    "command": f'python3 -c \'import pathlib,time; assert pathlib.Path("{scene}").exists(); time.sleep(1)\''}}
            return {"text": "STATUS: PARTIAL"}
    primary = Primary([])
    upstream = ThreadingHTTPServer(("127.0.0.1", model_port), primary.handler())
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    env = dict(os.environ, AGENT_PORT=str(runner_port), AGENT_WORK=str(work),
               AGENT_RUNNER_SECRET=ctrl.env.agent_runner_secret, OPENCODE_BIN=binary,
               NOVA_SHARE=str(share), NOVA_SKILLS=str(share / "skills"), OPENCODE_DISABLE_MODELS_FETCH="1",
               VELLUR_IMAGE_URL=f"http://127.0.0.1:{controller_port}/autopilot/api/agent/images")
    # Runner's executable option is OPENCODE_BIN? Set both names to the pinned binary.
    env["OPENCODE"] = binary
    log = (tmp_path / "runner.log").open("w")
    proc = subprocess.Popen([sys.executable, str(root / "agent/runner.py")], env=env, stdout=log, stderr=log)
    app = build_admin(ctrl, router=router, agent=manager)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=controller_port, log_level="error", lifespan="off"))
    serving = asyncio.create_task(server.serve())
    target = "review:vision"
    original_info, original_usable = router.info, router.usable
    monkeypatch.setattr(router, "info", lambda t: {"kind":"api","model":"vision","provider":"review","free":False,
        "cfg":{"base_url":"https://review.test/v1","reports_cost":False}} if t == target else original_info(t))
    monkeypatch.setattr(router, "usable", lambda t, **kw: (True,"","") if t == target else original_usable(t,**kw))
    monkeypatch.setattr(router, "supports", lambda t, c: t == target and c == "vision")
    monkeypatch.setattr(router, "price", lambda t: (0.01,0.1) if t == target else None)
    def judge(req):
        payload=json.loads(req.content)
        content=payload["messages"][-1]["content"]
        raw=base64.b64decode(next(p["image_url"]["url"] for p in content if p["type"]=="image_url").split(",")[1])
        image=Image.open(io.BytesIO(raw)).convert("RGB")
        assert image.getpixel((160,120)) == (0,0,0)
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps({"findings":[{
            "object":"exit text","problem":"black on black unreadable","action":"Change background:#000 to background:#fff",
            "evidence":"captured scene","confidence":0.99}]})}}],
            "usage":{"prompt_tokens":200,"completion_tokens":60}})
    await router.client.aclose()
    router.client=httpx.AsyncClient(transport=httpx.MockTransport(judge))
    try:
        for _ in range(100):
            try:
                response=await manager._runner("GET","/healthz",timeout=1)
                if response.status_code==200 and server.started: break
            except Exception:
                pass
            await asyncio.sleep(0.1)
        task=await manager.create("Improve the readability of this controlled visual scene.", "vellur-coder",
            critic_config=CriticConfig(enabled=True,target=target,allowed_targets=[target]))
        tid=task["id"]
        for _ in range(1200):
            if manager.task(tid)["state"] in ("done","failed","cancelled","timeout"): break
            await asyncio.sleep(0.1)
        state=manager.critic.state(tid)
        assert primary.received, (state, (tmp_path/"runner.log").read_text()[-3000:])
        assert "background:#fff" in Path(work,"t1/repo/index.html").read_text()
        assert state["attempts"] == 1
        assert primary.received_alternative
        runner_state=(await manager._runner("GET",f"/tasks/{tid}")).json()
        assert runner_state["execution"]["infrastructure_inspections_reused"] == 1
        assert any(row["stage"]=="delivery" and row.get("consumer")=="native model request boundary" for row in state["history"])
        assert len(list(Path(work,"t1/shots").glob("critic-*.png"))) == 1
        after = tmp_path / "after.png"
        await asyncio.to_thread(subprocess.run, ["node", str(capture), pw,
            f"http://127.0.0.1:{runner_port}/tasks/{tid}/preview/", str(after)], check=True,
            capture_output=True, timeout=20)
        assert Image.open(after).convert("RGB").getpixel((160,120)) == (255,255,255)
    finally:
        await manager.close()
        server.should_exit=True
        await serving
        proc.terminate()
        await asyncio.to_thread(proc.wait,10)
        upstream.shutdown()
        log.close()


def test_native_hook_reuses_markdown_capture_and_injects_one_compact_recovery(tmp_path):
    root=Path(__file__).resolve().parents[2]
    home=tmp_path/"home"
    home.mkdir()
    (home/"critic-enabled.json").write_text("true")
    (home/"execution-feedback.json").write_text(json.dumps({"id":"repeat1","message":"Repeated unchanged verification; inspect evidence."}))
    captures=tmp_path/".playwright-cli"
    captures.mkdir()
    Image.new("RGB",(8,8),"white").save(captures/"page.png")
    script=tmp_path/"hooks.mjs"
    script.write_text('''
import plugin from "''' + (root/"agent/tools/critic-lifecycle.mjs").as_uri() + '''";
const routes=[];globalThis.fetch=async (url, opts)=>{routes.push([url,JSON.parse(opts.body)]);return {ok:true,json:async()=>({})}};
const hooks=await plugin({directory:process.argv[2]});
await hooks['tool.execute.after']({tool:'bash',args:{}},{output:'[Screenshot](.playwright-cli/page.png)'});
await hooks['tool.execute.after']({tool:'bash',args:{}},{output:'[Screenshot](.playwright-cli/page.png)'});
const first={system:[]},second={system:[]},child={system:[]};
await hooks['chat.message']({sessionID:'primary'});
await hooks['experimental.chat.system.transform']({sessionID:'child'},child);
if(child.system.length) throw Error('feedback consumed by child agent');
await hooks['experimental.chat.system.transform']({sessionID:'primary'},first);
await hooks['experimental.chat.system.transform']({sessionID:'primary'},second);
console.log(JSON.stringify({routes,first:first.system,second:second.system}));
''')
    result=subprocess.run(["node",str(script),str(tmp_path)],env=dict(os.environ,HOME=str(home)),capture_output=True,text=True,check=True)
    observed=json.loads(result.stdout)
    assert len(observed["routes"])==1 and observed["routes"][0][1]["path"]==str(captures/"page.png")
    assert len(observed["first"])==1 and not observed["second"]
    assert len(observed["first"][0])<900


def test_automatic_end_captures_reuse_current_evidence_but_not_stale(rn, tmp_path, monkeypatch):
    from types import SimpleNamespace
    task=make_task(rn,tmp_path,{"index.html":"<html>scene</html>"})
    task["run"]=1
    for name,size in (("desktop",(1440,900)),("phone",(390,844))):
        file=Path(rn.task_tmp(task),name+".png")
        Image.new("RGB",size,"white").save(file)
        rn.route_critic_capture(task,str(file))
    launches=[]
    monkeypatch.setattr(rn,"_run_group",lambda *a,**k: launches.append(a) or SimpleNamespace(returncode=0))
    rn.auto_shots(1,task)
    assert not launches
    Path(task["dir"],"repo/index.html").write_text("<html>new content needs new captures</html>")
    rn.auto_shots(1,task)
    assert len(launches)==2


def test_godot_export_change_invalidates_visual_advice_without_a_source_edit(rn, tmp_path):
    task=make_task(rn,tmp_path,{"project.godot":"config_version=5", ".nova/godot-web/index.pck":"old"})
    first=rn.visual_revision(task)
    source=rn.fingerprint(str(Path(task["dir"],"repo")))
    Path(task["dir"],"repo/.nova/godot-web/index.pck").write_text("replacement export")
    assert rn.fingerprint(str(Path(task["dir"],"repo")))==source
    assert rn.visual_revision(task)!=first
