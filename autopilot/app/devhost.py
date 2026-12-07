"""NOVA Game Studio: native development host (docs/GAME-STUDIO.md, "Native development host").

The real Unity Editor runs on the owner's own PC; NOVA never runs Unity or renders video. NOVA queues fixed jobs for
the paired home relay (app/xbox.py job queue, relay bearer token, outbound polling), whose optional Unity module
(static/xbox-relay/nova_unity_host.py) drives the Editor with Unity CLI Loop. The owner looks at and edits the scene
in the native Editor through Sunshine/Moonlight on the home network; NOVA only stores that address.

Fails closed: nothing is queued until the owner authorised the host in Game Studio AND a relay reports the Unity module
enabled (not as administrator). Agent changes reach the PC only when the owner presses "Try on my PC" for a task: NOVA
then pushes that task's checked change set (protected paths refused) to `nova-dev/task-<id>` (no GitHub Actions run:
the workflow only builds `nova-ci/**`) and the relay checks out exactly that commit. No model call in any of this.
"""
from __future__ import annotations

import json
import time

from pydantic import BaseModel

from .gamestudio import StudioError, _loads, protection_rules

SETTING = "studio_devhost"
SIMPLE = {"get": "unity_checkout", "open": "unity_open", "compile": "unity_compile", "logs": "unity_logs",
          "tests": "unity_tests", "play": "unity_play", "stop": "unity_stop", "screenshot": "unity_screenshot",
          "back": "unity_back", "checkpoint": "unity_checkpoint"}
ONLINE_S = 90


class DevHost:
    def __init__(self, studio):
        self.studio, self.db = studio, studio.db

    # ── authorisation and status ──────────────────────────────────────────────────────────────────────────────────
    def authorized(self) -> bool:
        return bool((self.db.kv_get(SETTING, {}) or {}).get("authorized"))

    def authorize(self, on: bool) -> dict:
        self.db.kv_set(SETTING, {"authorized": bool(on), "at": time.time()})
        self.db.event("info", "studio", f"Game Studio development host {'authorised' if on else 'switched off'} by the owner")
        return self.status()

    def _relays(self) -> list:
        if not self.db.one("SELECT name FROM sqlite_master WHERE type='table' AND name='xbox_relays'"):
            return []
        out = []
        for r in self.db.all("SELECT * FROM xbox_relays WHERE revoked=0 ORDER BY id"):
            info = _loads(r["info"], {})
            out.append({"id": r["id"], "name": r["name"], "version": info.get("version"),
                        "online": bool(r["last_seen"] and time.time() - r["last_seen"] < ONLINE_S),
                        "unity": info.get("unity") or {"enabled": False}})
        return out

    def status(self) -> dict:
        relays = self._relays()
        host = next((r for r in relays if r["online"] and r["unity"].get("enabled") and not r["unity"].get("refusal")), None)
        if not self.authorized():
            state, why = "off", "The owner has not switched on the development host in Game Studio."
        elif not relays:
            state, why = "no_relay", "No home relay is paired (Settings → Xbox console → Pair a relay)."
        elif not any(r["online"] for r in relays):
            state, why = "offline", "The home relay is offline: the PC is off or the relay is not running."
        elif not host:
            r = next(r for r in relays if r["online"])
            u = r["unity"]
            ver = tuple(int(x) for x in str(r.get("version") or "0").split(".")[:3] if x.isdigit())
            if u.get("refusal"):
                why = u["refusal"]
            elif u.get("missing") or ver < (1, 3, 0):
                why = "The home relay is too old: run xbox-relay.ps1 from a new relay kit once (it keeps the pairing)."
            else:
                why = "The Unity host is off on the PC: run unity-setup (see the setup guide)."
            state = "not_enabled"
        elif not host["unity"].get("uloop"):
            state, why = "no_uloop", "Unity CLI Loop (uloop) is not installed on the PC."
        else:
            state, why = "ready", ""
        return {"authorized": self.authorized(), "state": state, "reason": why, "relays": relays,
                "host": host and {"relay": host["name"], "uloop": host["unity"].get("uloop"), "root": host["unity"].get("root"),
                                  "projects": host["unity"].get("projects") or {}}}

    def _need_ready(self) -> dict:
        st = self.status()
        if st["state"] != "ready":
            raise StudioError("host_unavailable", "Native editing is unavailable: " + st["reason"], 409, {"host": st})
        return st

    # ── jobs ──────────────────────────────────────────────────────────────────────────────────────────────────────
    def _queue(self, pid: int, action: str, params: dict) -> dict:
        busy = [j for j in self.db.all("SELECT * FROM xbox_jobs WHERE status IN ('queued','claimed') AND action LIKE 'unity_%'")
                if _loads(j["params"], {}).get("project_id") == pid]
        if any(j["action"] == action for j in busy):
            raise StudioError("busy", "the same action is already waiting for the PC", 409)
        if len(busy) >= 3:
            raise StudioError("busy", "three actions are already waiting for the PC; wait for them", 409)
        jid = self.db.x("INSERT INTO xbox_jobs(build_id,action,status,created,params) VALUES(NULL,?,?,?,?)",
                        (action, "queued", time.time(), json.dumps({"project_id": pid, **params}))).lastrowid
        return self._job(jid)

    def _job(self, jid: int) -> dict:
        return self.studio.agent.xbox._job_public(self.db.one("SELECT * FROM xbox_jobs WHERE id=?", (jid,)))

    def project(self, pid: int) -> dict:
        r = self.studio._row(pid)
        st = self.status()
        jobs = [self._job(j["id"]) for j in self.db.all("SELECT * FROM xbox_jobs WHERE action LIKE 'unity_%' ORDER BY id DESC LIMIT 200")
                if _loads(j["params"], {}).get("project_id") == pid][:20]
        here = ((st.get("host") or {}).get("projects") or {}).get(r["repo"]) or {}
        return {"status": st, "repo": r["repo"], "branch": r["branch"], "checkout": here, "jobs": jobs,
                "metrics": self.metrics(pid)}

    def action(self, pid: int, name: str) -> dict:
        if name not in SIMPLE:
            raise StudioError("invalid", f"unknown development host action {name}")
        r = self.studio._row(pid)
        if _loads(r["origin"], {}).get("status") in ("importing", "failed"):
            raise StudioError("not_ready", "finish the import first", 409)
        self._need_ready()
        params = {"repo": r["repo"], "branch": r["branch"]}
        if name == "checkpoint":
            params["protected"] = [g for _, g in protection_rules(_loads(r["protection"], {}))]
            params["message"] = "Game Studio checkpoint (native Editor)"
        return self._queue(pid, SIMPLE[name], params)

    async def try_task(self, pid: int, tid: int, capture: bool = False, by: str = "owner", playtest: dict | None = None) -> dict:
        """The owner approves an agent task's change for the PC: NOVA pushes the checked change set to nova-dev/task-<id>
        (no Actions run) and the relay checks out exactly that commit and compiles it there."""
        from .agent import GitHub
        r = self.studio._row(pid)
        self._need_ready()
        agent = self.studio.agent
        t = agent.task(tid) or {}
        if not t:
            raise StudioError("not_found", "no such agent task", 404)
        if t.get("repo") != r["repo"]:
            raise StudioError("invalid", "that task works on another repository", 409)
        if not agent.github_token():
            raise StudioError("no_token", "NOVA has no GitHub token (Agent → GitHub connection)", 409)
        files, fetch = await agent.task_files(tid)
        if not files:
            raise StudioError("empty", "the task has no changed files yet", 409)
        agent.studio_guard(tid, [f["path"] for f in files])       # protected paths: refused, nothing pushed
        gh = GitHub(agent.github_token(), agent.github_transport, timeout=120)
        try:
            ref = f"nova-dev/task-{tid}"
            sha = await gh._commit(r["repo"], await gh.head_sha(r["repo"], r["branch"]), files,
                                   f"NOVA: task {tid} for the owner's development host (not built by GitHub Actions)", fetch)
            try:
                await gh._req("POST", f"/repos/{r['repo']}/git/refs", json={"ref": f"refs/heads/{ref}", "sha": sha})
            except Exception:  # noqa: BLE001 — the ref exists: move it (its own throwaway branch)
                await gh._req("PATCH", f"/repos/{r['repo']}/git/refs/heads/{ref}", json={"sha": sha, "force": True})
        finally:
            await gh.c.aclose()
        who = {"owner": "owner sent", "auto": "Live Director sent (automatic)", "agent": "agent asked to capture",
               "playtest": "agent asked to playtest", "verify": "NOVA's verification sent"}.get(by, by)
        self.db.event("info", "studio", f"{who} task {tid} to the development host", project=pid, sha=sha[:12])
        params = {"repo": r["repo"], "branch": r["branch"], "ref": ref, "sha": sha, "task_id": tid}
        if capture:              # Live Director (app/director.py): compile, then capture the real views in Play Mode
            s = self.studio.director.settings(pid) if getattr(self.studio, "director", None) else {}
            params.update(capture=True, views=s.get("views") or ["game", "scene"], scene=s.get("scene") or "", by=by)
        if playtest is not None:  # agent playtest / NOVA verification: compile + EditMode/PlayMode tests + metrics
            params.update(by=by, **{k: playtest[k] for k in ("filter_type", "filter", "modes", "timeout") if k in playtest})
            return self._queue(pid, "unity_playtest", params)
        return self._queue(pid, "unity_try", params)

    async def send_to_agent(self, pid: int, jid: int) -> dict:
        """Concise compile diagnostics from the PC go back to the same agent session (one message, no CI run)."""
        j = self.db.one("SELECT * FROM xbox_jobs WHERE id=? AND action='unity_try'", (jid,))
        params = _loads(j["params"], {}) if j else {}
        if not j or params.get("project_id") != pid or j["status"] not in ("done", "failed"):
            raise StudioError("not_found", "no finished 'try on my PC' result for this project", 404)
        res = _loads(j["result"], {})
        msgs = ((res.get("unity") or {}).get("messages") or [])
        errors = [m for m in msgs if m.get("severity") == "error"]
        if not errors:
            raise StudioError("nothing", "the change compiled on the PC without errors: nothing to send", 409)
        lines = [f"- {m.get('file') or '?'}:{m.get('line') or '?'} {m.get('message')}" for m in errors[:20]]
        text = ("Unity on the owner's PC compiled your change (commit " + str(params.get("sha", ""))[:10] + ") and reported "
                f"{len(errors)} compile error(s). Fix them in the same files; do not change unrelated code:\n" + "\n".join(lines))
        await self.studio.agent.message(int(params["task_id"]), text)
        self.db.event("info", "studio", f"compile errors from the development host sent to task {params['task_id']}", project=pid)
        return {"sent": len(errors), "task_id": params["task_id"]}

    def metrics(self, pid: int) -> dict:
        """Measured on the owner's PC (seconds reported by the relay); empty until the host has run something."""
        out: dict = {"open": [], "compile": [], "try": [], "ci_runs_avoided": 0}
        for j in self.db.all("SELECT * FROM xbox_jobs WHERE action IN ('unity_open','unity_compile','unity_try') AND status='done' "
                             "ORDER BY id DESC LIMIT 200"):
            if _loads(j["params"], {}).get("project_id") != pid:
                continue
            u = _loads(j["result"], {}).get("unity") or {}
            key = j["action"][len("unity_"):]
            if isinstance(u.get("seconds"), (int, float)):
                out[key].append({"seconds": u["seconds"], "cache": u.get("cache"), "at": j["finished"]})
            if key in ("compile", "try"):
                out["ci_runs_avoided"] += 1
        for k in ("open", "compile", "try"):
            out[k] = out[k][:10]
        return out


class OnBody(BaseModel):
    on: bool = False


class TryBody(BaseModel):
    task_id: int


def register(app, svc, admin, admin_write, call) -> DevHost:
    from fastapi import Depends

    host = DevHost(svc)
    svc.devhost = host
    from . import director
    director.register(app, svc, host, admin, admin_write, call)
    P = "/autopilot/api/studio"

    @app.get(P + "/host", dependencies=[Depends(admin)])
    async def host_status():
        return await call(host.status)

    @app.put(P + "/host", dependencies=[Depends(admin_write)])
    async def host_authorize(body: OnBody):
        return await call(host.authorize, body.on)

    @app.get(P + "/projects/{pid}/host", dependencies=[Depends(admin)])
    async def host_project(pid: int):
        return await call(host.project, pid)

    @app.post(P + "/projects/{pid}/host/try", dependencies=[Depends(admin_write)])
    async def host_try(pid: int, body: TryBody):
        return await call(host.try_task, pid, body.task_id)

    @app.post(P + "/projects/{pid}/host/jobs/{jid}/send", dependencies=[Depends(admin_write)])
    async def host_send(pid: int, jid: int):
        return await call(host.send_to_agent, pid, jid)

    @app.post(P + "/projects/{pid}/host/{name}", dependencies=[Depends(admin_write)])
    async def host_action(pid: int, name: str):
        return await call(host.action, pid, name)

    return host
