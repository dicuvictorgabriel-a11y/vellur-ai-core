"""Deterministic HTTP + SQLite + real orchestration adapter tests; only native runner I/O is stubbed."""
import asyncio
import copy
import contextlib
import json

import httpx
import pytest
import pytest_asyncio

from app.agent import AgentManager
from app.api import build_admin
from app.synapse import SynapseAgent, SynapseRouter, register, validate
from app.synapse_contract import ConfigurationError, ContractError, request_body
from test_synapse import config, plane_for


@pytest_asyncio.fixture
async def pilot(rig, monkeypatch):
    ctrl = rig(agent_runner_url="http://runner", agent_runner_secret="x" * 32)
    data = config()
    data["max_continuations"] = 1
    data["settings"]["agent_quality_corrections"] = 1
    plane = plane_for(ctrl, data)
    snapshot = await plane.refresh(force=True)
    ctrl.settings.control_plane = plane
    router = SynapseRouter(ctrl, plane)
    agent = SynapseAgent(ctrl, router, plane)
    tid = ctrl.db.x("INSERT INTO tasks(created,updated,state,model,prompt,runs) VALUES(1,1,'queued','vellur-coder','Contract fixture',1)").lastrowid
    agent._save_quality(tid, {"enabled": True, "attempts": 0, "limit": 99, "history": [], "budget_usd": 0})
    agent._record_snapshot(agent.task(tid), snapshot)
    state = plane.state(tid)
    state.update(prompt="Contract fixture", first=True)
    plane.save(tid, state)
    calls = []
    async def runner(method, path, **kwargs):
        calls.append((method, path))
        return httpx.Response(200, json={})
    monkeypatch.setattr(agent, "_runner", runner)
    app = build_admin(ctrl, router=router, agent=agent)
    register(app, plane)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                headers={"X-Synapse-Token": plane.secret}) as client:
        class Fixture:
            async def post(self, action, **fields):
                return await client.post("/synapse/internal/" + action, json={"contract_version": 1, "task_id": tid, **fields})
            async def prepare(self):
                result = await self.post("prepare", config_digest=snapshot["digest"], execution_id="exec-1", run=1, initial_run=1)
                assert result.status_code == 200, result.text
                return result.json()
            async def execute(self, mode, status=None, key=None):
                status = status or agent.status(tid)
                return await self.post("execute", mode=mode, execution_id="exec-1", run=status["run"],
                                       initial_run=status["initial_run"], config_digest=status["config_digest"],
                                       idempotency_key=key or status["idempotency_keys"][mode])
            async def settle(self):
                if tid in agent.steps:
                    await agent.steps[tid]
                return (await self.post("status")).json()
        f = Fixture()
        f.ctrl, f.plane, f.agent, f.client, f.tid, f.snapshot, f.runner_calls = ctrl, plane, agent, client, tid, snapshot, calls
        yield f
    await agent.close()
    await plane.close()
    await ctrl.close()


def assert_status(value):
    assert value["contract_version"] == 1
    for key in ("task_id", "run", "initial_run", "continuations", "max_continuations", "corrections", "max_corrections"):
        assert type(value[key]) is int and value[key] >= 0, (key, value[key])
    for key in ("phase_done", "terminal", "cancelled", "needs_continuation", "can_continue", "can_correct", "visual", "idempotent_replay"):
        assert type(value[key]) is bool, (key, value[key])
    for key in ("config_digest", "execution_id", "state", "outcome", "phase", "phase_state", "quality", "classification", "correction_blocker"):
        assert isinstance(value[key], str), (key, value[key])
    assert len(value["config_digest"]) == 64
    assert set(value["idempotency_keys"]) == {"initial", "continue", "correct"}
    assert not any(v is None for v in value.values())
    assert "undefined" not in json.dumps(value)


def install_outcomes(monkeypatch, fixture, outcomes):
    calls = []
    async def run(self, tid, prompt, first, *args, **kwargs):
        calls.append((tid, prompt, first))
        result = outcomes[len(calls) - 1]
        if isinstance(result, Exception):
            raise result
        state, outcome, correctable = result
        self._set(tid, state=state, outcome=outcome,
                  report=json.dumps({"outcome": outcome, "stop_reason": "length" if outcome == "incomplete" else "stop"}))
        q = self.quality(tid)
        q["last"] = {"run": self.task(tid)["runs"], "delivery": "failed" if correctable else "verified",
                     "correctable": correctable, "checks": [], "criteria": [], "failed": [], "blockers": [], "shots": []}
        self._save_quality(tid, q)
    monkeypatch.setattr(AgentManager, "_one_run", run)
    return calls


async def test_complete_native_contract_lifecycle(pilot, monkeypatch):
    p = pilot
    calls = install_outcomes(monkeypatch, p, [("done", "incomplete", False), ("done", "needs_attention", True), ("publishing", "completed", False)])
    initial = await p.prepare()
    assert_status(initial)
    assert initial["max_continuations"] == initial["max_corrections"] == 1
    # Emulate exactly the n8n HTTP node chain; each response is the next node's full input.
    for mode, expected_run in (("initial", 1), ("continue", 2), ("correct", 3)):
        before = p.agent.status(p.tid)
        if mode == "continue": assert before["can_continue"] is True
        if mode == "correct": assert before["can_correct"] is True
        admitted = await p.execute(mode, before)
        assert admitted.status_code == 200, admitted.text
        assert_status(admitted.json())
        assert admitted.json()["run"] == expected_run
        replay = await p.execute(mode, before)
        assert replay.status_code == 200 and replay.json()["idempotent_replay"] is True
        state = await p.settle()
        assert_status(state)
        assert state["phase_done"] is True
    final = await p.post("finalize", execution_id="exec-1", run=3)
    assert final.status_code == 200
    assert_status(final.json())
    assert final.json()["terminal"] is True and final.json()["state"] == "done" and final.json()["outcome"] == "completed"
    events_before = p.ctrl.db.one("SELECT COUNT(*) AS n FROM task_events")["n"]
    again = await p.post("finalize", execution_id="exec-1", run=3)
    assert again.json()["idempotent_replay"] is True
    assert p.ctrl.db.one("SELECT COUNT(*) AS n FROM task_events")["n"] == events_before
    assert len(calls) == 3


@pytest.mark.parametrize("field,bad", [("task_id", None), ("task_id", True), ("task_id", 1.5), ("task_id", "undefined"),
    ("run", None), ("run", True), ("run", "1"), ("contract_version", 2), ("contract_version", True),
    ("execution_id", None), ("execution_id", "undefined"), ("config_digest", "undefined")])
async def test_diagnostics_name_the_invalid_field_without_echoing_input(pilot, field, bad):
    result = await pilot.post("status", **{field: bad})
    assert result.status_code == (409 if field == "contract_version" else 400)
    body = result.json()
    assert body["details"][0]["field"] == field
    assert body["retryable"] is False
    assert "input" not in body["details"][0]


async def test_bad_json_body_envelope_and_unknown_action(pilot):
    for content in ("{", "[]", "null", '"text"'):
        response = await pilot.client.post("/synapse/internal/status", content=content, headers={"Content-Type": "application/json"})
        assert response.status_code == 400
        assert response.json()["details"][0]["field"] == "body"
    assert (await pilot.post("not-an-action")).status_code == 404


async def test_legacy_requests_and_prepare_share_the_status_shape(pilot):
    legacy = await pilot.client.post("/synapse/internal/status", json={"task_id": str(pilot.tid)})
    assert legacy.status_code == 200
    before = legacy.json()
    assert_status(before)
    prepared = await pilot.prepare()
    assert set(before) == set(prepared)
    assert prepared["task_id"] == pilot.tid and prepared["run"] == 1
    assert prepared["config_digest"] == pilot.snapshot["digest"]
    assert (await pilot.post("prepare", config_digest=pilot.snapshot["digest"], execution_id="exec-2")).status_code == 409
    assert (await pilot.post("status", execution_id="exec-2")).status_code == 403
    assert (await pilot.post("status", config_digest="0" * 64)).status_code == 409


@pytest.mark.parametrize("key", ["initial:undefined", "initial:null", "initial:NaN", "", None])
async def test_invalid_idempotency_never_starts_execution(pilot, key):
    await pilot.prepare()
    result = await pilot.post("execute", mode="initial", execution_id="exec-1", idempotency_key=key)
    assert result.status_code == 400 and result.json()["details"][0]["field"] == "idempotency_key"
    assert not pilot.agent.steps
    assert not pilot.ctrl.db.all("SELECT key FROM kv WHERE key LIKE 'synapse_step_%'")


async def test_idempotency_conflicts_concurrency_and_stale_commands(pilot, monkeypatch):
    calls = install_outcomes(monkeypatch, pilot, [("done", "incomplete", False), ("done", "incomplete", False)])
    before = await pilot.prepare()
    one, two = await asyncio.gather(pilot.execute("initial", before), pilot.execute("initial", before))
    assert one.status_code == two.status_code == 200
    await pilot.settle()
    conflict = await pilot.execute("continue", key=before["idempotency_keys"]["initial"])
    assert conflict.status_code == 409 and conflict.json()["error"] == "idempotency_conflict"
    assert (await pilot.execute("continue")).status_code == 200
    await pilot.settle()
    stale = await pilot.execute("continue", before, key="different-key")
    assert stale.status_code == 409 and stale.json()["error"] == "stale_run"
    assert len(calls) == 2


@pytest.mark.parametrize("mode,outcome,correctable", [("continue", "incomplete", False), ("correct", "needs_attention", True)])
async def test_snapshot_is_single_limit_authority(pilot, monkeypatch, mode, outcome, correctable):
    p = pilot
    install_outcomes(monkeypatch, p, [("done", outcome, correctable), ("done", outcome, correctable)])
    await p.prepare()
    assert (await p.execute("initial")).status_code == 200
    await p.settle()
    # Attempt to raise both mutable QA policy and the newly published configuration mid-request.
    q = p.agent.quality(p.tid); q.update(limit=99, attempts=0); p.agent._save_quality(p.tid, q)
    p.plane.latest["config"]["max_continuations"] = 2
    p.plane.latest["config"]["settings"]["agent_quality_corrections"] = 3
    assert (await p.execute(mode)).status_code == 200
    state = await p.settle()
    assert state["max_continuations"] == state["max_corrections"] == 1
    q = p.agent.quality(p.tid); q.update(limit=99, attempts=0); p.agent._save_quality(p.tid, q)
    state = p.agent.status(p.tid)
    assert state["can_continue" if mode == "continue" else "can_correct"] is False
    assert (await p.execute(mode)).status_code == 409


@pytest.mark.parametrize("moment", ["before_initial", "between_phases", "during_phase"])
async def test_cancellation_vetoes_every_future_phase(pilot, monkeypatch, moment):
    p = pilot
    entered, finish = asyncio.Event(), asyncio.Event()
    calls = []
    async def run(self, tid, *args, **kwargs):
        calls.append(tid); entered.set()
        if moment == "during_phase": await finish.wait()
        self._set(tid, state="done", outcome="incomplete", report=json.dumps({"outcome": "incomplete", "stop_reason": "length"}))
    monkeypatch.setattr(AgentManager, "_one_run", run)
    await p.prepare()
    if moment != "before_initial":
        assert (await p.execute("initial")).status_code == 200
        await entered.wait()
        if moment == "between_phases": await p.settle()
    await p.agent.cancel(p.tid)
    await p.agent.cancel(p.tid)
    assert len(p.runner_calls) == 1  # cancellation is idempotent
    state = p.agent.status(p.tid)
    assert state["cancelled"] is True and not state["can_continue"] and not state["can_correct"]
    if moment == "during_phase":
        assert (await p.post("finalize", execution_id="exec-1")).status_code == 409
        finish.set(); await p.settle()
    assert (await p.execute("continue")).status_code == 409
    final = await p.post("finalize", execution_id="exec-1")
    assert final.status_code == 200 and final.json()["terminal"] is True
    assert final.json()["state"] == "cancelled" and final.json()["outcome"] == "cancelled"
    assert len(calls) == (0 if moment == "before_initial" else 1)


async def test_phase_failure_is_finalizable_and_does_not_leak_exception(pilot, monkeypatch):
    install_outcomes(monkeypatch, pilot, [RuntimeError("fixture-secret-do-not-echo")])
    await pilot.prepare()
    assert (await pilot.execute("initial")).status_code == 200
    state = await pilot.settle()
    assert_status(state)
    assert state["phase_state"] == "failed" and state["phase_done"] is True
    assert state["last_error"]["code"] == "phase_failed" and "fixture-secret" not in json.dumps(state)
    assert (await pilot.execute("correct")).status_code == 409
    final = await pilot.post("finalize", execution_id="exec-1")
    assert final.status_code == 200 and final.json()["terminal"] is True and final.json()["state"] == "failed"


async def test_finalization_cannot_skip_initial_phase(pilot):
    await pilot.prepare()
    response = await pilot.post("finalize", execution_id="exec-1")
    assert response.status_code == 409 and response.json()["error"] == "not_started"
    assert pilot.agent.status(pilot.tid)["terminal"] is False


async def test_stale_qa_cannot_trigger_correction(pilot, monkeypatch):
    install_outcomes(monkeypatch, pilot, [("done", "needs_attention", True)])
    await pilot.prepare(); await pilot.execute("initial"); await pilot.settle()
    q = pilot.agent.quality(pilot.tid); q["last"]["run"] = 999; pilot.agent._save_quality(pilot.tid, q)
    assert pilot.agent.status(pilot.tid)["can_correct"] is False
    assert (await pilot.execute("correct")).status_code == 409


async def test_native_request_budget_still_vetoes_correction(pilot, monkeypatch):
    install_outcomes(monkeypatch, pilot, [("done", "needs_attention", True)])
    await pilot.prepare(); await pilot.execute("initial"); await pilot.settle()
    pilot.agent.set_quality_budget(pilot.tid, 0.01)
    monkeypatch.setattr(pilot.agent.router, "tag_cost", lambda tag: 0.02)
    state = pilot.agent.status(pilot.tid)
    assert state["can_correct"] is False and "budget" in state["correction_blocker"]
    assert (await pilot.execute("correct")).status_code == 409


async def test_followup_generation_prevents_replaying_old_commands(pilot, monkeypatch):
    p = pilot
    calls = install_outcomes(monkeypatch, p, [("done", "partial", False), ("done", "partial", False)])
    old = await p.prepare(); await p.execute("initial", old, key="legacy-fixed-key"); await p.settle()
    await p.post("finalize", execution_id="exec-1")
    p.agent._set(p.tid, runs=2, state="queued")
    p.agent._record_snapshot(p.agent.task(p.tid), p.snapshot)
    state = p.plane.state(p.tid); state.update(prompt="follow-up", first=False); p.plane.save(p.tid, state)
    assert p.agent.quality(p.tid)["attempts"] == 0
    assert (await p.post("prepare", config_digest=p.snapshot["digest"], execution_id="exec-1", initial_run=1)).status_code == 409
    new = await p.post("prepare", config_digest=p.snapshot["digest"], execution_id="exec-2", initial_run=2, run=2)
    assert new.status_code == 200
    stale = await p.execute("initial", old)
    assert stale.status_code == 409 and stale.json()["error"] == "stale_generation"
    result = await p.post("execute", mode="initial", execution_id="exec-2", idempotency_key="legacy-fixed-key", run=2, initial_run=2)
    assert result.status_code == 200 and result.json()["idempotent_replay"] is False
    await p.settle()
    assert len(calls) == 2


async def test_resume_reattaches_without_dispatching_or_starting_another_phase(pilot, monkeypatch):
    p = pilot
    await p.prepare()
    state = p.plane.state(p.tid)
    state["step"] = {"mode": "initial", "status": "running", "key": "initial:1", "run": 1}
    p.plane.save(p.tid, state)
    p.agent._set(p.tid, state="running")
    calls = []
    async def follow(tid, *args, **kwargs):
        calls.append(tid); p.agent._set(tid, state="done", outcome="partial")
    async def forbidden(*args, **kwargs):
        raise AssertionError("Recovery must not start another initial phase")
    monkeypatch.setattr(p.agent, "_follow", follow)
    monkeypatch.setattr(AgentManager, "_one_run", forbidden)
    await p.agent.recover_synapse(); await p.settle()
    assert calls == [p.tid] and p.agent.status(p.tid)["phase_done"] is True


async def test_server_state_errors_are_not_reported_as_bad_request(pilot):
    state = pilot.plane.state(pilot.tid)
    state["snapshot"]["config"]["max_continuations"] = None
    pilot.plane.save(pilot.tid, state)
    result = await pilot.post("status")
    assert result.status_code == 409 and result.json()["error"] == "invalid_state"


@pytest.mark.parametrize("path,bad", [("memory.records", "6"), ("memory.records", True), ("memory.characters", 1000.9),
    ("settings.agent_quality_corrections", None), ("classification.default_class", "missing"),
    ("classification.modifiers", None), ("allowed_tools", [{}]), ("source", []), ("release", None)])
def test_invalid_configuration_has_safe_field_diagnostics(path, bad):
    data = config()
    parent = data
    parts = path.split(".")
    for part in parts[:-1]: parent = parent[part]
    parent[parts[-1]] = bad
    with pytest.raises(ConfigurationError) as caught: validate(data)
    assert caught.value.details[0]["field"].startswith(parts[0])


async def test_configuration_preflight_and_version_discovery_are_readonly(pilot):
    before = pilot.plane.state(pilot.tid)
    metadata = await pilot.client.get("/synapse/internal/contract")
    assert metadata.status_code == 200 and metadata.json()["supported_contract_versions"] == [1]
    good = await pilot.post("validate", config=config())
    assert good.status_code == 200 and good.json()["valid"] is True
    bad = config(); bad["system_prompt"] = "secret"
    response = await pilot.post("validate", config=bad)
    assert response.status_code == 400 and response.json()["details"][0]["field"] == "system_prompt"
    assert '"secret"' not in response.text
    assert pilot.plane.state(pilot.tid) == before


@pytest.mark.parametrize("mode,outcome,correctable", [("continue", "incomplete", False), ("correct", "needs_attention", True)])
async def test_zero_snapshot_limit_is_enforced(pilot, monkeypatch, mode, outcome, correctable):
    p = pilot
    snap = copy.deepcopy(p.snapshot)
    snap["config"]["max_continuations"] = 0
    snap["config"]["settings"]["agent_quality_corrections"] = 0
    p.agent._record_snapshot(p.agent.task(p.tid), snap)
    state = p.plane.state(p.tid); state.update(prompt="Contract fixture", first=True); p.plane.save(p.tid, state)
    install_outcomes(monkeypatch, p, [("done", outcome, correctable)])
    await p.prepare(); await p.execute("initial"); await p.settle()
    status = p.agent.status(p.tid)
    assert status["max_continuations"] == status["max_corrections"] == 0
    assert status["can_continue"] is status["can_correct"] is False
    assert (await p.execute(mode)).status_code == 409


@pytest.mark.parametrize("state", ["failed", "timeout", "over_budget"])
async def test_native_failure_without_python_exception_is_a_failed_phase(pilot, monkeypatch, state):
    install_outcomes(monkeypatch, pilot, [(state, state, False)])
    await pilot.prepare(); await pilot.execute("initial")
    status = await pilot.settle()
    assert status["phase_state"] == "failed" and status["phase_done"] is True
    assert not status["can_continue"] and not status["can_correct"]
    assert (await pilot.post("finalize", execution_id="exec-1")).json()["terminal"] is True


async def test_dispatch_failure_stops_runner_and_finalizes_without_leaking_secrets(pilot):
    p = pilot
    await p.plane.http.aclose()
    sent = []
    def transport(request):
        sent.append(request)
        return httpx.Response(503)
    p.plane.http = httpx.AsyncClient(transport=httpx.MockTransport(transport), headers={"X-Synapse-Token": p.plane.secret})
    await p.agent._drive(p.tid, "fixture", True)
    status = p.agent.status(p.tid)
    assert status["terminal"] is True and status["state"] == "failed" and status["phase_done"] is True
    assert status["last_error"]["code"] == "orchestration_failed"
    assert "x-synapse-token" not in sent[0].headers
    assert sent[0].headers["Authorization"].startswith("Bearer ")
    assert p.plane.secret not in json.dumps(status)
    assert p.runner_calls == [("POST", f"/tasks/{p.tid}/cancel")]


async def test_invalid_published_configuration_keeps_last_good_snapshot_but_blocks_new_admission(pilot):
    p = pilot
    previous = copy.deepcopy(p.plane.latest)
    bad = config(); bad["memory"]["records"] = "6"
    await p.plane.http.aclose()
    p.plane.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=bad)))
    with pytest.raises(ContractError) as error:
        await p.agent.create("A sufficiently long request", "vellur-coder")
    assert error.value.code == "invalid_configuration" and error.value.status == 503
    assert error.value.details[0]["field"] == "memory.records"
    assert p.plane.latest == previous
    assert p.ctrl.db.one("SELECT COUNT(*) AS n FROM tasks")["n"] == 1
    assert p.agent.status(p.tid)["config_digest"] == p.snapshot["digest"]


async def test_persistent_idempotency_after_agent_reconstruction_and_legacy_journal(pilot, monkeypatch):
    p = pilot
    calls = install_outcomes(monkeypatch, p, [("done", "partial", False)])
    before = await p.prepare(); await p.execute("initial", before); await p.settle()
    reconstructed = SynapseAgent(p.ctrl, p.agent.router, p.plane)
    try:
        result = await reconstructed.execute_phase(p.tid, "initial", "exec-1", before["idempotency_keys"]["initial"], run=1)
        assert result["idempotent_replay"] is True and len(calls) == 1
        # A journal entry written before hardening also prevents a duplicate native execution.
        p.ctrl.db.kv_set(f"synapse_step_{p.tid}_initial:1", {"mode": "initial", "run": 1})
        legacy = await reconstructed.execute_phase(p.tid, "initial", "exec-1", "initial:1")
        assert legacy["idempotent_replay"] is True and len(calls) == 1
    finally:
        await reconstructed.close()
        p.plane.agent = p.agent


async def test_native_request_admission_is_idempotent_and_conflicting_reuse_is_rejected(pilot, monkeypatch):
    p = pilot
    state = p.plane.state(p.tid); state["terminal"] = True; p.plane.save(p.tid, state)
    p.agent._set(p.tid, state="done", outcome="partial")
    async def no_dispatch(*args, **kwargs): pass
    monkeypatch.setattr(p.agent, "_drive", no_dispatch)
    headers = {"X-Vellur-Admin": p.ctrl.env.admin_header_secret, "X-Vellur-Request": "1", "Idempotency-Key": "contract-admission-fixture"}
    body = {"description": "Create a small marker file.", "start": True, "model": "vellur-coder"}
    before_count = p.ctrl.db.one("SELECT COUNT(*) AS n FROM tickets")["n"]
    first = await p.client.post("/autopilot/api/tickets", json=body, headers=headers)
    assert first.status_code == 200 and first.json().get("task_id"), first.text
    replay = await p.client.post("/autopilot/api/tickets", json=body, headers=headers)
    assert replay.status_code == 200 and replay.json() == first.json()
    assert replay.headers["Idempotency-Replayed"] == "true"
    conflict = await p.client.post("/autopilot/api/tickets", json={**body, "description": "Different request."}, headers=headers)
    assert conflict.status_code == 409
    assert p.ctrl.db.one("SELECT COUNT(*) AS n FROM tasks")["n"] == 2
    assert p.ctrl.db.one("SELECT COUNT(*) AS n FROM tickets")["n"] == before_count + 1


async def test_service_desk_cancellation_also_stops_orchestration_between_phases(pilot, monkeypatch):
    p = pilot
    install_outcomes(monkeypatch, p, [("done", "incomplete", False)])
    await p.prepare(); await p.execute("initial"); await p.settle()
    ticket = p.ctrl.db.one("SELECT ticket_id FROM ticket_runs WHERE task_id=?", (p.tid,))
    assert ticket
    response = await p.client.post(f"/autopilot/api/tickets/{ticket['ticket_id']}/cancel", json={},
                                  headers={"X-Vellur-Admin": p.ctrl.env.admin_header_secret, "X-Vellur-Request": "1"})
    assert response.status_code == 200
    state = p.agent.status(p.tid)
    assert state["cancelled"] is True and not state["can_continue"]
    assert (await p.execute("continue")).status_code == 409


@pytest.mark.parametrize("mode,outcome,correctable", [("continue", "incomplete", False), ("correct", "needs_attention", True)])
async def test_failed_phase_admission_rolls_back_counters_run_and_idempotency_together(pilot, monkeypatch, mode, outcome, correctable):
    p = pilot
    calls = install_outcomes(monkeypatch, p, [("done", outcome, correctable), ("done", "partial", False)])
    await p.prepare(); await p.execute("initial"); await p.settle()
    state_before = p.plane.state(p.tid)
    quality_before = p.agent.quality(p.tid)
    real = p.ctrl.db.transaction
    @contextlib.contextmanager
    def failing_transaction():
        with real() as connection:
            yield connection
            raise OSError("fixture private error")
    monkeypatch.setattr(p.ctrl.db, "transaction", failing_transaction)
    response = await p.execute(mode)
    assert response.status_code == 500 and response.json()["error"] == "internal_error"
    assert "fixture private error" not in response.text
    assert p.plane.state(p.tid) == state_before
    assert p.agent.quality(p.tid) == quality_before
    assert p.agent.task(p.tid)["runs"] == 1 and len(calls) == 1
    monkeypatch.setattr(p.ctrl.db, "transaction", real)
    assert (await p.execute(mode)).status_code == 200
    await p.settle()
    assert p.agent.task(p.tid)["runs"] == 2 and len(calls) == 2
