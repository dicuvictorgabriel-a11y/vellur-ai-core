"""Control-plane regressions: no real network, no paid calls, no production process changes."""
import asyncio
import copy
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dev"))
from synapse_workflows import generate
from app.agent import AgentManager, AgentError
from app.api import build_admin
from app.settings import SettingsError
from app.synapse import ControlPlane, SynapseAgent, SynapseRouter, CURRENT, OWNED, validate, register


def config():
    result = {}
    for node in generate({})[0]["nodes"]:
        if "jsonOutput" in node.get("parameters", {}):
            result.update(json.loads(node["parameters"]["jsonOutput"]))
    result["settings"]["routes"]["vellur-coder"] = ["openrouter:test"]
    result["source"] = {"workflow_id": "SynapseConfiguration01", "execution_id": "config-1"}
    return result


def plane_for(ctrl, configuration=None):
    data = configuration or config()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=data) if req.method == "GET" else httpx.Response(202, json={"accepted": True}))
    return ControlPlane(ctrl.db, "http://n8n/webhook", "test-only-key-" * 4, transport=transport)


def test_snapshot_digest_excludes_ephemeral_execution_id():
    a = config(); b = copy.deepcopy(a)
    b["source"]["execution_id"] = "config-2"
    assert validate(a)["digest"] == validate(b)["digest"]
    b["system_prompt"] += "\nUse the SYNAPSE-B marker."
    assert validate(a)["digest"] != validate(b)["digest"]


@pytest.mark.parametrize("field,value", [("monthly_budget_usd", 100000), ("agent_tools_rea_web", True), ("agent_auto_publish", True)])
def test_workflow_cannot_take_over_security_settings(field, value):
    data = config()
    data["settings"][field] = value
    with pytest.raises(ValueError, match="ownership"):
        validate(data)


@pytest.mark.asyncio
async def test_managed_settings_rejected_and_snapshots_isolated(rig):
    ctrl = rig()
    plane = plane_for(ctrl)
    old = await plane.refresh(force=True)
    ctrl.settings.control_plane = plane
    with pytest.raises(SettingsError, match="Managed by n8n"):
        ctrl.settings.update({"routes": {}})
    ctrl.settings.update({"agent_max_usd": 0.1})
    assert ctrl.settings.get()["agent_max_usd"] == 0.1
    plane.latest["config"]["settings"]["routes"]["vellur-coder"] = ["openrouter:changed"]
    with plane.bind(old):
        assert ctrl.settings.get()["routes"]["vellur-coder"] == ["openrouter:test"]
        await asyncio.sleep(0)
        assert ctrl.settings.get()["routes"]["vellur-coder"] == ["openrouter:test"]
    assert CURRENT.get() is None
    assert ctrl.settings.get()["routes"]["vellur-coder"] == ["openrouter:changed"]
    await plane.close(); await ctrl.close()


@pytest.mark.asyncio
async def test_n8n_failure_blocks_admission_without_task(rig):
    ctrl = rig(agent_runner_url="http://runner", agent_runner_secret="x" * 32)
    plane = ControlPlane(ctrl.db, "http://n8n/webhook", "x" * 40,
                         transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    router = SynapseRouter(ctrl, plane)
    agent = SynapseAgent(ctrl, router, plane)
    with pytest.raises(httpx.HTTPStatusError):
        await agent.create("Create a small test file", "vellur-coder")
    assert ctrl.db.one("SELECT COUNT(*) AS n FROM tasks")["n"] == 0
    await agent.close(); await plane.close(); await ctrl.close()


@pytest.mark.asyncio
async def test_execution_lease_and_phase_idempotency(rig, monkeypatch):
    ctrl = rig(agent_runner_url="http://runner", agent_runner_secret="x" * 32)
    plane = plane_for(ctrl)
    snapshot = await plane.refresh()
    ctrl.settings.control_plane = plane
    router = SynapseRouter(ctrl, plane)
    agent = SynapseAgent(ctrl, router, plane)
    now = 1800000000
    tid = ctrl.db.x("INSERT INTO tasks(created,updated,state,model,prompt,runs) VALUES(?,?,?,?,?,?)",
                    (now, now, "queued", "vellur-coder", "a test task", 1)).lastrowid
    task = agent.task(tid)
    agent._record_snapshot(task, snapshot)
    state = plane.state(tid)
    state.update(prompt="a test task", first=True)
    plane.save(tid, state)
    calls = []
    async def one_run(self, *args, **kwargs):
        calls.append(args)
        self._set(tid, state="done", outcome="partial", report=json.dumps({"outcome": "partial"}))
    monkeypatch.setattr(AgentManager, "_one_run", one_run)
    await agent.prepare(tid, snapshot["digest"], "execution-1")
    with pytest.raises(AgentError, match="already owns"):
        await agent.prepare(tid, snapshot["digest"], "execution-2")
    await agent.execute_phase(tid, "initial", "execution-1", "initial:1")
    await asyncio.sleep(0); await asyncio.sleep(0)
    await agent.execute_phase(tid, "initial", "execution-1", "initial:1")
    assert len(calls) == 1
    with pytest.raises(AgentError, match="already started"):
        await agent.execute_phase(tid, "initial", "execution-1", "initial:other")
    result = await agent.finalize(tid, "execution-1")
    assert result["terminal"] is True
    await agent.close(); await plane.close(); await ctrl.close()


@pytest.mark.asyncio
async def test_authenticated_backend_readonly_and_internal_auth(rig):
    ctrl = rig()
    plane = plane_for(ctrl)
    await plane.refresh()
    ctrl.settings.control_plane = plane
    router = SynapseRouter(ctrl, plane)
    agent = SynapseAgent(ctrl, router, plane)
    app = build_admin(ctrl, router=router, agent=agent)
    register(app, plane)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        bad = await client.post("/synapse/internal/status", json={"task_id": 1})
        assert bad.status_code == 401
        out = await client.put("/autopilot/api/settings", json={"agent_quality_corrections": 3},
                               headers={"X-Vellur-Admin": ctrl.env.admin_header_secret, "X-Vellur-Request": "1"})
        assert out.status_code == 400
        assert "Managed by n8n" in out.text
        # An unauthenticated caller cannot fill the persistent idempotency ledger.
        denied = await client.post("/autopilot/api/tickets", json={"description": "a request"}, headers={"Idempotency-Key": "test-denied"})
        assert denied.status_code == 401
        assert not ctrl.db.all("SELECT key FROM kv WHERE key LIKE 'synapse_admission_%'")
    await agent.close(); await plane.close(); await ctrl.close()


def test_native_workflows_have_real_decision_loops_and_no_secrets():
    configuration, main = generate({})
    assert any(n["type"] == "n8n-nodes-base.if" for n in main["nodes"])
    assert any(n["type"] == "n8n-nodes-base.wait" for n in main["nodes"])
    assert not any("langchain" in n["type"] for n in main["nodes"])
    assert "_drive" not in json.dumps(main)
    assert main["connections"]["Run bounded correction with NOVA findings"]["main"][0][0]["node"] == "Wait without occupying a worker"
    assert main["settings"]["saveDataSuccessExecution"] == "none"


def test_pilot_db_isolates_tasks_and_reuses_authority(tmp_path):
    from app.db import DB
    from app.synapse_db import SynapseDB
    authority = DB(str(tmp_path / "production.db"))
    authority.settings_put({"monthly_budget_usd": 12})
    authority.kv_set("llm_keys", {"test": "fixture-not-a-live-key"})
    authority.x("INSERT INTO tasks(created,updated,state,model,prompt) VALUES(1,1,'running','vellur-coder','production task')")
    pilot = SynapseDB(str(tmp_path / "pilot.db"), str(tmp_path / "production.db"))
    cur = pilot.x("INSERT INTO tasks(created,updated,state,model,prompt) VALUES(1,1,'running','vellur-coder','pilot task')")
    assert cur.lastrowid > 1000000000
    assert authority.one("SELECT COUNT(*) AS n FROM tasks")["n"] == 1
    assert pilot.one("SELECT COUNT(*) AS n FROM tasks")["n"] == 1
    assert pilot.settings_get()["monthly_budget_usd"] == 12
    assert pilot.kv_get_shared("llm_keys")["test"] == "fixture-not-a-live-key"
    pilot.x("INSERT INTO usage(ts,month,role,target,provider,model,ok,cost_usd,cost_source) VALUES(1,'2026-12','vellur-coder','test:m','test','m',1,0.01,'estimate')")
    assert authority.one("SELECT SUM(cost_usd) AS cost FROM usage")["cost"] == 0.01
    assert pilot.one("SELECT SUM(cost_usd) AS cost FROM usage")["cost"] == 0.01
    pilot.kv_set("synapse_private_state", {"a": 1})
    assert authority.kv_get("synapse_private_state") is None
    pilot._c.close(); authority._c.close()
