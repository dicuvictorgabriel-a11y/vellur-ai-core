"""Every API path the React app calls must exist on the server.

2026-12-06: Providers → Load catalog called `providers/{name}/catalog`, but the route is `llm/providers/{name}/catalog`,
so the owner only ever saw "ApiError: Not Found" and could not load any model list. This test reads the literal paths in
frontend/src/api/client.ts and checks each against the routes of the real admin app."""
import re
from pathlib import Path

import httpx

from app.agent import AgentManager
from app.api import build_admin
from app.router import Router

CLIENT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "client.ts"
PREFIX = "/autopilot/api/"


def client_paths() -> set[str]:
    src = CLIENT.read_text()
    out = set()
    for m in re.finditer(r"request<", src):
        seg = src[m.end():m.end() + 800]
        mm = re.search(r">\(\s*([`\"])(.*?)\1", seg, re.S)
        if mm:
            out.add(mm.group(2))
    out.update(re.findall(r"\$\{API_BASE\}([^`\"]+)", src))
    paths = set()
    for raw in out:
        path = re.sub(r"\$\{[^}]*\}", "{x}", raw.split("?")[0]).split("${")[0]
        if path and not path.startswith("{x}"):
            paths.add(path.lstrip("/"))
    return paths


def route_templates(app) -> list[list[str]]:
    """Route paths under the API prefix, split into segments ("*" for a parameter)."""
    out = []
    for r in app.routes:
        path = getattr(r, "path", "")
        if path.startswith(PREFIX):
            out.append(["*" if seg.startswith("{") else seg for seg in path[len(PREFIX):].split("/")])
    return out


def served(path: str, routes: list[list[str]]) -> bool:
    segs = path.split("/")
    return any(len(r) == len(segs) and all(a == "*" or b == "{x}" or a == b for a, b in zip(r, segs)) for r in routes)


def test_every_client_path_has_a_server_route(rig):
    ctrl = rig(agent_runner_url="http://agent:7070", agent_runner_secret="r" * 32)
    router = Router(ctrl, transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    mgr = AgentManager(ctrl, router, runner_transport=httpx.MockTransport(lambda r: httpx.Response(500)),
                       github_transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    routes = route_templates(build_admin(ctrl, router=router, agent=mgr))
    paths = client_paths()
    assert len(paths) > 40, "the client parser found too few paths: the test would prove nothing"
    missing = sorted(p for p in paths if not served(p, routes))
    assert not missing, f"the React app calls API paths the server does not have: {missing}"
