import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.visual_critic import VisualCritic, CriticConfig, ReviewInput, SceneRelation
from tests.test_agent import agents, WRITE
from tests.test_attachments import PNG


@pytest.fixture
def harness(tmp_path):
    class DB:
        rows = {}
        def kv_get(self, key): return self.rows.get(key)
        def kv_set(self, key, value): self.rows[key] = value.copy()
    class Policy:
        released = []
        def reserve(self, *a, **k): return 1, ""
        def release(self, rid): self.released.append(rid)
    class Router:
        policy = Policy()
        calls = 0
        wait = None
        def supports(self, *a): return True
        def info(self, *a): return {"kind": "api"}
        def usable(self, *a, **k): return True, "", ""
        def price(self, *a): return (0.01, 0.1)
        def tag_cost(self, *a): return 0.0001
        async def _send(self, *args):
            self.calls += 1
            if self.wait: await self.wait.wait()
            content = {"findings": [{"object": "exit", "problem": "blocked path", "action": "move crate",
                                    "evidence": "front view", "confidence": 0.95}]}
            return SimpleNamespace(status=200, stream=None,
                content=json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode())
    path = tmp_path / "view.png"
    from PIL import Image
    Image.new("RGB", (32, 32), (50, 50, 50)).save(path)
    agent = SimpleNamespace(db=DB(), router=Router(), rev="one", task=lambda tid: {"state": "running", "prompt": "Accessible room"},
                            shot_path=lambda tid, name: str(path) if name == "view.png" else None,
                            quality=lambda tid: {}, _ev=lambda *a, **k: None)
    async def runner(*a):
        return SimpleNamespace(json=lambda: {"revision": agent.rev})
    agent._runner = runner
    critic = VisualCritic(agent)
    return critic, agent


def enable(c):
    c.configure(1, CriticConfig(enabled=True, target="test:vision", allowed_targets=["test:vision"]))


async def test_off_by_default_and_explicit_target_permissions(harness):
    c, a = harness
    data = ReviewInput(shots=["view.png"])
    assert (await c.submit(1, data))["status"] == "disabled"
    c.configure(1, CriticConfig(enabled=True, target="test:vision"))
    assert (await c.submit(1, data))["status"] == "unavailable"
    assert a.router.calls == 0


async def test_real_background_delivery_dedup_and_staleness(harness):
    c, a = harness
    enable(c)
    a.router.wait = asyncio.Event()
    data = ReviewInput(shots=["view.png"], purpose="usable exit")
    assert (await c.submit(1, data))["status"] == "pending"
    assert (await c.submit(1, data))["status"] == "pending"
    await asyncio.sleep(0)
    assert not c.jobs[1].done()
    a.router.wait.set()
    await c.jobs[1]
    result = await c.findings(1)
    assert result["findings"][0]["action"] == "move crate"
    assert (await c.submit(1, data))["status"] == "deduplicated"
    a.rev = "two"
    assert (await c.findings(1)) == {"status": "stale"}
    assert a.router.calls == 1
    await c.close()


async def test_scene_semantics_are_local_advisory_and_cost_nothing(harness):
    c, a = harness
    enable(c)
    for name, kind, measured, lo, hi in [
        ("exit width", "clearance", 0.3, 0.8, 2), ("chair/table ratio", "proportion", 3, 0.4, 1),
        ("wheel support", "contact", 1, 0, 0.1), ("door facing", "orientation", 180, -10, 10)]:
        data = ReviewInput(purpose="usable room", relations=[SceneRelation(name=name, kind=kind, measured=measured, minimum=lo, maximum=hi)])
        result = await c.submit(1, data)
        assert result["findings"] and "requires engine verification" in result["findings"][0]["evidence"]
    assert a.router.calls == 0


async def test_budget_limit_restart_and_stale_inflight(harness):
    c, a = harness
    c.configure(1, CriticConfig(enabled=True, target="test:vision", allowed_targets=["test:vision"], budget_usd=0))
    assert (await c.submit(1, ReviewInput(shots=["view.png"])))["status"] == "budget"
    enable(c)
    a.router.wait = asyncio.Event()
    await c.submit(1, ReviewInput(shots=["view.png"]))
    a.rev = "changed"
    a.router.wait.set()
    await c.jobs[1]
    assert c.state(1)["result"]["status"] == "stale"
    restored = VisualCritic(a)
    assert restored.state(1)["attempts"] == 1
    assert restored.state(1)["reserved_usd"] > 0
    await c.close()


async def test_configuration_api_is_authenticated(agents):
    ctrl, router, manager, runner, gh, admin = agents()
    task = (await admin.post("/autopilot/api/agent/tasks", json={"prompt": "Build a room"}, headers=WRITE))
    # Other creation parameters are validated by the established task API.
    response = await admin.put("/autopilot/api/agent/tasks/98765/visual-critic",
                               json={"enabled": True}, headers=WRITE)
    assert response.status_code == 404
    response = await admin.get("/autopilot/api/agent/critic/1")
    assert response.status_code == 401
    await manager.close()


async def test_timeout_keeps_reservation_and_falls_back(harness, monkeypatch):
    from app import visual_critic
    monkeypatch.setattr(visual_critic, "TIMEOUT_SECONDS", 0.01)
    c, a = harness
    enable(c)
    a.router.wait = asyncio.Event()
    await c.submit(1, ReviewInput(shots=["view.png"]))
    await c.jobs[1]
    assert c.state(1)["result"]["reason"] == "TimeoutError"
    assert c.state(1)["reserved_usd"] > 0
    assert a.router.policy.released == [1]


async def test_similar_screens_do_not_invoke_provider_twice(harness):
    from PIL import Image
    c, a = harness
    enable(c)
    path = Path(a.shot_path(1, "view.png"))
    Image.new("RGB", (32, 32), (50, 50, 50)).save(path)
    await c.submit(1, ReviewInput(shots=["view.png"]))
    await c.jobs[1]
    s = c.state(1)
    s["submitted"] = 0
    c.db.kv_set("visual_critic_1", s)
    Image.new("RGB", (32, 32), (51, 50, 50)).save(path)
    assert (await c.submit(1, ReviewInput(shots=["view.png"])))["status"] == "deduplicated"
    assert a.router.calls == 1


async def test_existing_router_records_critic_usage_without_changing_primary(harness, rig):
    import httpx
    import time
    from app.router import Router
    c, a = harness
    ctrl = rig()
    def upstream(req):
        payload = json.loads(req.content)
        assert payload["model"] == "vision" and payload["max_tokens"] == 768
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"findings":[]}'}}],
                                         "usage": {"prompt_tokens": 200, "completion_tokens": 20}})
    router = Router(ctrl, transport=httpx.MockTransport(upstream))
    router.update_provider("openai", {"api_key": "test-key-not-real", "base_url": "https://critic.test/v1"})
    ctrl.settings.update({"prices": {"openai:vision": [0.01, 0.1]}})
    ctrl.db.kv_set("llm_catalog_meta_openai", {"models": {"vision": {"capabilities": ["vision"]}}})
    primary = ctrl.settings.get()["routes"]
    a.router = router
    c = VisualCritic(a)
    c.configure(1, CriticConfig(enabled=True, target="openai:vision", allowed_targets=["openai:vision"]))
    started = time.perf_counter()
    result = await c.submit(1, ReviewInput(shots=["view.png"]))
    latency = time.perf_counter() - started
    assert result["status"] == "pending"
    await c.jobs[1]
    result = await c.findings(1)
    assert result["status"] == "ready" and result["recorded_usd"] > 0
    assert ctrl.settings.get()["routes"] == primary
    print(f"Mock-provider dispatch {latency*1000:.3f} ms, assessment {result['seconds']} s")
    await c.close()
    await router.client.aclose()


async def test_valid_semantic_constraints_do_not_create_false_findings(harness):
    c, a = harness
    enable(c)
    data = ReviewInput(relations=[SceneRelation(name="walkway", kind="clearance", measured=1,
                                               minimum=0.8, maximum=2)])
    assert (await c.submit(1, data))["findings"] == []
    assert a.router.calls == 0
