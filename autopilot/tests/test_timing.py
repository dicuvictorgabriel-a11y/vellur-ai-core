"""Agent time accounting (app/timing.py) and the stalled-stream timeout (app/router.py STREAM_STALL_S)."""
import httpx
import pytest

from app import router as router_mod
from app import timing
from app.agent import normalize
from app.proxy import build_proxy
from app.router import Router

KEY = {"Authorization": "Bearer vllm-test"}


def ev(ts, kind, run=1, **data):
    return {"ts": ts, "run": run, "kind": kind, "data": data}


def test_time_is_split_into_model_tool_and_idle_with_explained_gaps():
    t0 = 1000.0
    events = [ev(t0, "status", text="Agent started"),
              ev(t0 + 70, "tool", tool="bash", title="npm test", ms=20000),        # 50..70 s
              ev(t0 + 300, "text", text="done"), ev(t0 + 302, "report")]
    usage = [{"ts": t0 + 40, "latency_ms": 40000, "ok": 1, "status": 200, "out_tokens": 800, "model": "m", "provider": "p"},
             {"ts": t0 + 300, "latency_ms": 60000, "ok": 1, "status": 200, "out_tokens": 300, "model": "m", "provider": "p"},
             {"ts": t0 + 240, "latency_ms": 150000, "ok": 0, "status": 200, "out_tokens": 0, "model": "slow", "provider": "p",
              "error": "stream stalled: no data for 180 s"}]
    r = timing.analyse({"started": t0, "ended": t0 + 330}, events, usage)
    assert r["available"] and r["seconds"]["wall"] == 302
    # model: 0..40, 90..240 (stalled), 240..300 -> 250 s; tool alone: 50..70 -> 20 s; idle: 40..50, 70..90, 300..302
    assert r["seconds"]["model"] == 250 and r["seconds"]["tool_only"] == 20 and r["seconds"]["idle"] == 32
    assert r["slow_requests"][0]["seconds"] == 150 and "stalled" in r["slow_requests"][0]["error"]
    assert r["failed_requests"] == 1 and r["after_last_run_s"] == 28 and r["models"]["p:slow"]["failed"] == 1
    assert r["idle_gaps"] == []                                   # all idle stretches are shorter than MIN_GAP


def test_a_long_idle_gap_names_what_happened_around_it():
    t0 = 5000.0
    events = [ev(t0, "status", text="Agent started"), ev(t0 + 20, "tool", tool="read", title="a.py", ms=500),
              ev(t0 + 400, "tool", tool="edit", title="a.py", ms=500), ev(t0 + 420, "report")]
    usage = [{"ts": t0 + 19, "latency_ms": 19000, "ok": 1, "status": 200, "out_tokens": 10, "model": "m", "provider": "p"},
             {"ts": t0 + 420, "latency_ms": 20000, "ok": 1, "status": 200, "out_tokens": 10, "model": "m", "provider": "p"}]
    r = timing.analyse({"started": t0, "ended": t0 + 420}, events, usage)
    gap = r["idle_gaps"][0]
    assert gap["seconds"] >= 370 and gap["before"].startswith("tool read") and gap["after"].startswith("tool edit")
    assert r["share"]["idle"] > 80
    assert timing.analyse({"started": None}, [], [])["available"] is False


def test_tool_events_keep_opencodes_own_duration():
    kind, data = normalize({"type": "tool_use", "part": {"tool": "bash", "state": {
        "status": "completed", "input": {"command": "ls"}, "output": "x", "time": {"start": 1000, "end": 4500}}}})
    assert kind == "tool" and data["ms"] == 3500
    assert "ms" not in normalize({"type": "tool_use", "part": {"tool": "bash", "state": {"status": "completed"}}})[1]


class Stalling(httpx.AsyncBaseTransport):
    """A provider that starts a streamed reply and then goes silent (httpx raises ReadTimeout on the next read)."""

    def __init__(self):
        self.timeouts = []

    async def handle_async_request(self, request):
        self.timeouts.append(request.extensions.get("timeout"))

        class Body(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
                raise httpx.ReadTimeout("no data")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Body())


async def test_a_stalled_stream_fails_fast_and_is_recorded(rig):
    ctrl = rig()
    tr = Stalling()
    router = Router(ctrl, transport=tr)
    router.update_provider("deepseek", {"api_key": "sk-deepseek-secret-1234"})
    ctrl.settings.update({"routes": {"vellur-coder": ["deepseek:deepseek-chat"]}, "prices": {"deepseek:deepseek-chat": [0.15, 0.60]}})
    proxy = httpx.AsyncClient(transport=httpx.ASGITransport(app=build_proxy(ctrl, router=router)), base_url="http://p")
    try:          # the client sees the stream end early (ASGI test transports differ in how they surface it)
        await proxy.post("/v1/chat/completions", headers=KEY,
                         json={"model": "vellur-coder", "stream": True, "messages": [{"role": "user", "content": "hi"}]})
    except Exception:
        pass
    assert tr.timeouts[-1]["read"] == router_mod.STREAM_STALL_S <= 300      # not the general 900 s
    row = ctrl.db.one("SELECT ok,error FROM usage ORDER BY id DESC LIMIT 1")
    assert row["ok"] == 0 and "stalled" in row["error"]
    # a non-streamed request keeps the long timeout (a whole reply arrives at once)
    try:
        await proxy.post("/v1/chat/completions", headers=KEY, json={"model": "vellur-coder", "messages": [{"role": "user", "content": "hi"}]})
    except Exception:
        pass
    assert tr.timeouts[-1]["read"] == 900
