"""Service Desk: ticket lifecycle, revisions on the same agent session, recovery, migration, budget, billing."""
import json

import httpx

from app.billing import Billing
from app.router import Router
from test_agent import ADMIN, WRITE, agents, wait_final  # noqa: F401  (agents is a fixture)


async def ticket(admin, tid):
    return (await admin.get(f"/autopilot/api/tickets/{tid}", headers=ADMIN)).json()


async def test_request_lifecycle_review_revision_accept_close_reopen(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.runs = [runner.runs[0], runner.runs[0]]
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={
        "description": "Redesign the storefront hero\nMake it calmer and faster.", "repo": "o/r", "type": "design",
        "acceptance": "Lighthouse ≥ 90 on mobile"})
    t = r.json()
    assert r.status_code == 200 and t["number"] == f"NOVA-{t['id']:04d}" and t["title"] == "Redesign the storefront hero"
    assert t["profile"] == "creative" and t["status"] == "in_progress" and t["task_id"]
    task = mgr.task(t["task_id"])
    assert "Acceptance criteria" in task["prompt"] and "Lighthouse" in task["prompt"] and t["number"] in task["prompt"]
    await wait_final(mgr, t["task_id"])
    t = await ticket(admin, t["id"])
    assert t["status"] == "ready_for_review" and t["owner_action"] == "Review the result"

    # A revision continues the SAME agent session (no new task) and keeps the history.
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/revise", headers=WRITE, json={"text": "Use a darker hero image"})
    assert r.status_code == 200, r.text
    feedback = mgr.knowledge.search("darker hero", project="o/r")
    assert any(x["status"] == "proposed" and x["source"] == f"ticket:{t['id']} revision 2" for x in feedback)
    t2 = r.json()
    assert t2["task_id"] == t["task_id"] and t2["revision"] == 2 and t2["status"] == "in_progress"
    assert [x["mode"] for x in t2["runs"]] == ["new", "continued"]
    await wait_final(mgr, t["task_id"])
    assert mgr.task(t["task_id"])["runs"] == 2
    assert "Use a darker hero image" in runner.messages[-1]["prompt"]
    t2 = await ticket(admin, t["id"])
    assert t2["status"] == "ready_for_review"

    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/accept", headers=WRITE, json={"text": "Looks right"})
    assert r.json()["status"] == "resolved" and r.json()["resolution"] == "Looks right"
    # Execution state never overrides an owner decision.
    assert (await ticket(admin, t["id"]))["status"] == "resolved"
    assert (await admin.post(f"/autopilot/api/tickets/{t['id']}/close", headers=WRITE, json={})).json()["status"] == "closed"
    bad = await admin.post(f"/autopilot/api/tickets/{t['id']}/accept", headers=WRITE, json={})
    assert bad.status_code == 409 and bad.json()["error"] == "invalid_transition"
    assert (await admin.post(f"/autopilot/api/tickets/{t['id']}/reopen", headers=WRITE, json={})).json()["status"] == "waiting_input"
    kinds = [e["kind"] for e in (await ticket(admin, t["id"]))["events"]]
    assert kinds[0] == "created" and "revision" in kinds and "accepted" in kinds
    transitions = [(e["data"]["frm"], e["data"]["to"]) for e in (await ticket(admin, t["id"]))["events"] if e["kind"] == "status"]
    assert ("ready_for_review", "revision_requested") in transitions and ("closed", "waiting_input") in transitions


async def test_failed_execution_waits_for_input_and_retry_resumes(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.runs = [runner.runs[0], runner.runs[0]]
    t = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "Fix the flaky test", "repo": "o/r"})).json()
    await wait_final(mgr, t["task_id"])
    ctrl.db.x("UPDATE tasks SET state='failed', error='the agent process exited with code -9' WHERE id=?", (t["task_id"],))
    t = await ticket(admin, t["id"])
    assert t["status"] == "waiting_input" and t["owner_action"] == "Your input is needed"
    reason = [e for e in t["events"] if e["kind"] == "status"][-1]["data"]["reason"]
    assert "ran out of memory" in reason
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/retry", headers=WRITE)
    assert r.status_code == 200, r.text
    assert r.json()["runs"][-1]["mode"] == "continued" and r.json()["task_id"] == t["task_id"]
    await wait_final(mgr, t["task_id"])
    assert (await ticket(admin, t["id"]))["status"] == "ready_for_review"


async def test_retry_after_the_workspace_was_lost_starts_a_new_execution(agents):
    """Owner report 2026-12-03: the agent container restarted, the runner had no record of the execution, and every
    Retry repeated "the workspace of this task no longer exists". Retry must continue in a NEW execution instead."""
    import httpx
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.runs = [runner.runs[0], runner.runs[0]]
    t = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "Build the noise shader", "repo": "o/r"})).json()
    old = t["task_id"]
    await wait_final(mgr, old)
    ctrl.db.x("UPDATE tasks SET state='failed', error='lost' WHERE id=?", (old,))
    real = runner.handler

    def handler(req):
        if req.url.path.startswith(f"/tasks/{old}"):
            return httpx.Response(404, json={"error": "unknown task", "runner_started": 1764777120, "folder_exists": False})
        return real(req)

    mgr.runner._transport.handler = handler
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/retry", headers=WRITE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["runs"][-1]["mode"] == "transferred" and body["task_id"] != old
    lost = [e for e in body["events"] if e["kind"] == "workspace_lost"]
    assert lost and "no record of this task" in lost[0]["data"]["message"] and "only the latest" not in lost[0]["data"]["message"]
    prompt = mgr.task(body["task_id"])["prompt"]
    assert "no longer exists" in prompt and "from the start" in prompt and "Build the noise shader" in prompt
    await wait_final(mgr, body["task_id"])
    assert (await ticket(admin, t["id"]))["status"] == "ready_for_review"


async def test_unavailable_agent_keeps_the_request(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    mgr._check_can_run = lambda: (_ for _ in ()).throw(__import__("app.agent", fromlist=["AgentError"]).AgentError("unavailable", "agent runner offline", 503))
    r = await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "Write the docs page"})
    t = r.json()
    assert r.status_code == 200 and t["status"] == "waiting_input" and "offline" in t["warning"]
    assert t["executions"] == 0


async def test_cancel_stops_the_running_execution(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.finish_after = 10_000
    t = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "Long running job", "repo": "o/r"})).json()
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/cancel", headers=WRITE, json={})
    assert r.json()["status"] == "cancelled"
    task = await wait_final(mgr, t["task_id"])
    assert task["state"] == "cancelled"
    assert (await ticket(admin, t["id"]))["status"] == "cancelled"


async def test_budget_blocks_new_runs_until_override(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    runner.runs = [runner.runs[0], runner.runs[0]]
    t = (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "Small fix", "repo": "o/r", "budget_usd": 0.5})).json()
    await wait_final(mgr, t["task_id"])
    ctrl.db.x("INSERT INTO usage(ts,month,role,target,provider,model,ok,cost_usd,tag) VALUES(1,'2026-11','vellur-coder','x','x','x',1,0.75,?)",
              (f"task:{t['task_id']}",))
    t = await ticket(admin, t["id"])
    assert t["cost_usd"] == 0.75 and t["budget_left_usd"] == -0.25
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/revise", headers=WRITE, json={"text": "One more change"})
    assert r.status_code == 402 and r.json()["error"] == "over_budget"
    r = await admin.post(f"/autopilot/api/tickets/{t['id']}/revise", headers=WRITE, json={"text": "One more change", "override_budget": True})
    assert r.status_code == 200


async def test_existing_tasks_are_migrated_once_without_changes(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    task = (await admin.post("/autopilot/api/agent/tasks", headers=WRITE, json={"prompt": "Legacy task from before tickets", "repo": "o/r"})).json()
    # tasks created through the old API are linked on the next listing (additive migration)
    await wait_final(mgr, task["id"])
    ctrl.db.x("DELETE FROM ticket_runs")  # simulate a database from before tickets existed
    ctrl.db.x("DELETE FROM tickets")
    before = dict(ctrl.db.one("SELECT * FROM tasks WHERE id=?", (task["id"],)))
    lst = (await admin.get("/autopilot/api/tickets", headers=ADMIN)).json()["tickets"]
    mine = [x for x in lst if x["task_id"] == task["id"]]
    assert len(mine) == 1 and mine[0]["legacy"] == 1 and mine[0]["status"] == "ready_for_review"
    again = (await admin.get("/autopilot/api/tickets", headers=ADMIN)).json()["tickets"]
    assert len([x for x in again if x["task_id"] == task["id"]]) == 1
    assert dict(ctrl.db.one("SELECT * FROM tasks WHERE id=?", (task["id"],))) == before


async def test_validation_and_unknown_ticket(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    assert (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "x"})).status_code == 400
    assert (await admin.post("/autopilot/api/tickets", headers=WRITE, json={"description": "valid text", "type": "nope"})).status_code == 400
    assert (await admin.get("/autopilot/api/tickets/9999", headers=ADMIN)).status_code == 404
    assert (await admin.post("/autopilot/api/tickets", json={"description": "no csrf header"})).status_code in (401, 403)


async def test_openrouter_balance_is_read_server_side_and_key_never_returned(rig):
    ctrl = rig()
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.url.path, req.headers.get("authorization")))
        if req.url.path == "/api/v1/credits":
            return httpx.Response(200, json={"data": {"total_credits": 20.0, "total_usage": 17.5}})
        if req.url.path == "/api/v1/key":
            return httpx.Response(200, json={"data": {"label": "nova", "limit": 10, "usage": 3, "limit_remaining": 7,
                                                      "is_free_tier": False, "usage_monthly": 3}})
        return httpx.Response(404)

    router = Router(ctrl, transport=httpx.MockTransport(handler))
    key = "sk-or-v1-" + "k" * 40
    router.update_provider("openrouter", {"api_key": key})
    out = await Billing(router).overview()
    o = [p for p in out["providers"] if p["name"] == "openrouter"][0]
    assert o["balance"] == {"total_credits": 20.0, "total_usage": 17.5, "available": 2.5}
    assert o["key"]["limit_remaining"] == 7 and o["low"] is True
    assert o["billing_url"].startswith("https://openrouter.ai/")
    assert key not in json.dumps(out)
    assert all(auth == f"Bearer {key}" for _, auth in seen)


async def test_openrouter_errors_are_reported_not_raised(rig):
    ctrl = rig()
    router = Router(ctrl, transport=httpx.MockTransport(lambda req: httpx.Response(403, json={"error": "forbidden"})))
    router.update_provider("openrouter", {"api_key": "sk-or-v1-" + "z" * 40})
    o = [p for p in (await Billing(router).overview())["providers"] if p["name"] == "openrouter"][0]
    assert o["balance"] is None and any("cannot read" in e for e in o["errors"])


async def test_visual_judge_configuration_reaches_ticket_execution(agents, monkeypatch):
    ctrl, router, manager, runner, gh, admin = agents()
    target = "review:vision"
    original_info, original_usable = router.info, router.usable
    monkeypatch.setattr(router, "info", lambda t: {"kind": "api"} if t == target else original_info(t))
    monkeypatch.setattr(router, "supports", lambda t, cap: t == target and cap == "vision")
    monkeypatch.setattr(router, "price", lambda t: (0.01, 0.1) if t == target else None)
    monkeypatch.setattr(router, "usable", lambda t, **kw: (True, "", "") if t == target else original_usable(t, **kw))
    config = {"enabled": True, "target": target, "allowed_targets": [target], "budget_usd": 0.03}
    response = await admin.post("/autopilot/api/tickets", headers=WRITE,
                               json={"description": "Build an accessible room", "visual_critic": config})
    assert response.status_code == 200, response.text
    tid = response.json()["task_id"]
    assert manager.critic.state(tid)["config"] == config
    options = json.loads(ctrl.db.one("SELECT options FROM tickets WHERE id=?", (response.json()["id"],))["options"])
    assert options["visual_critic"] == config
    await wait_final(manager, tid)
    assert runner.meta["auto_screenshots"] is True
    assert "nova-critic" in runner.meta["prompt"] or not ctrl.settings.get()["agent_workflow_intelligence"]
    await manager.close()


async def test_visual_judge_rejects_unavailable_target_before_creating_ticket(agents):
    ctrl, router, manager, runner, gh, admin = agents()
    response = await admin.post("/autopilot/api/tickets", headers=WRITE,
        json={"description": "Build a room", "visual_critic": {
            "enabled": True, "target": "missing:vision", "allowed_targets": ["missing:vision"]}})
    assert response.status_code == 400
    assert not ctrl.db.all("SELECT id FROM tickets")
    await manager.close()
