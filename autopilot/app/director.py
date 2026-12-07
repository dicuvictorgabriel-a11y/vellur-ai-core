"""NOVA Game Studio: Live Director (docs/GAME-STUDIO.md, "Live Director").

The owner supervises an agent's game work from a phone like a director: real captures of the Unity Game and Scene views
from the Editor on their own PC, short Play Mode recordings, a timeline with before/after comparisons, and notes
pinned on a capture that go to the agent working on the game. Built entirely on the native development host
(app/devhost.py): the same relay job queue, the same fixed Unity CLI Loop actions, the same fail-closed checks.

* No remote desktop, no continuous capture: a capture happens when someone asks (owner or agent) or after an agent run
  ends with a change (only when the owner switched "automatic" on). No model looks at captures unless the agent opens
  them itself.
* Agent code reaches the PC only as a checked change set (protected paths refused) pushed to `nova-dev/task-<id>`;
  automatic and agent-requested captures each need the owner's own switch, and agent requests are rate limited.
* Notes to a running agent wait (the agent reads them with `nova-director notes`); whatever is left when the run ends
  is sent as one follow-up in the same session, with the pinned capture attached.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import time

from fastapi import HTTPException, Request
from pydantic import BaseModel

from .gamestudio import StudioError, _loads

FINAL = ("done", "failed", "cancelled", "timeout", "over_budget")
AGENT_PER_HOUR = 6           # agent-requested compile + capture cycles per task and hour
TICK_S = 15
SCHEMA = """
CREATE TABLE IF NOT EXISTS gs_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, task_id INTEGER NOT NULL, job_id INTEGER,
  view TEXT, x REAL, y REAL, text TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, delivered REAL
);
CREATE INDEX IF NOT EXISTS gs_notes_task ON gs_notes(task_id, status);
"""
DEFAULTS = {"auto": False, "agent": False, "scene": "", "views": ["game", "scene"], "record_seconds": 8}
LABELS = {"unity_capture": "Capture", "unity_record": "Recording", "unity_try": "Agent change", "unity_screenshot": "Screenshot"}


class Director:
    def __init__(self, studio, host):
        self.studio, self.host, self.db = studio, host, studio.db
        self.db._c.executescript(SCHEMA)
        self._last_tick = 0.0
        self._lock = asyncio.Lock()

    # ── settings ──────────────────────────────────────────────────────────────────────────────────────────────────
    def settings(self, pid: int) -> dict:
        return {**DEFAULTS, **(self.db.kv_get(f"studio_director_{pid}", {}) or {})}

    def set_settings(self, pid: int, body: dict) -> dict:
        self.studio._row(pid)
        cur = self.settings(pid)
        if "auto" in body:
            cur["auto"] = bool(body["auto"])
        if "agent" in body:
            cur["agent"] = bool(body["agent"])
        if "scene" in body:
            from .xbox import SCENE_RE
            sc = str(body.get("scene") or "")
            if sc and not SCENE_RE.match(sc):
                raise StudioError("invalid", "choose a scene from the project's list")
            cur["scene"] = sc
        if "views" in body:
            vs = [v for v in (body.get("views") or []) if v in ("game", "scene")]
            cur["views"] = list(dict.fromkeys(vs)) or ["game"]
        if "record_seconds" in body:
            cur["record_seconds"] = max(2, min(20, int(body.get("record_seconds") or 8)))
        self.db.kv_set(f"studio_director_{pid}", cur)
        self._mark_seen(pid)                         # automatic captures start from the next agent run, never old ones
        self.db.event("info", "studio", f"Live Director settings changed (automatic {'on' if cur['auto'] else 'off'}, "
                                        f"agent captures {'on' if cur['agent'] else 'off'})", project=pid)
        return cur

    # ── tasks linked to the project (through its Service Desk requests) ───────────────────────────────────────────
    def project_of(self, tid: int):
        if not self.studio._has_tickets():
            return None
        row = self.db.one("SELECT t.options FROM ticket_runs r JOIN tickets t ON t.id=r.ticket_id WHERE r.task_id=? "
                          "ORDER BY r.id DESC LIMIT 1", (tid,))
        return (_loads(row["options"], {}).get("studio") or {}).get("project_id") if row else None

    def tasks(self, pid: int) -> list:
        if not self.studio._has_tickets():
            return []
        rows = self.db.all("SELECT r.task_id, t.title, t.options FROM ticket_runs r JOIN tickets t ON t.id=r.ticket_id "
                           "ORDER BY r.id DESC LIMIT 300")
        out, seen = [], set()
        for r in rows:
            if r["task_id"] in seen or (_loads(r["options"], {}).get("studio") or {}).get("project_id") != pid:
                continue
            seen.add(r["task_id"])
            t = self.db.one("SELECT * FROM tasks WHERE id=?", (r["task_id"],))
            if t:
                out.append({"id": t["id"], "title": r["title"], "state": t["state"], "ended": t["ended"],
                            "runs": t.get("runs") or 1, "running": t["state"] not in FINAL})
            if len(out) >= 10:
                break
        return out

    def _mark_seen(self, pid: int) -> None:
        self.db.kv_set(f"studio_director_seen_{pid}", {str(t["id"]): f"{t['runs']}:{t['ended']}" for t in self.tasks(pid)})

    # ── captures, recordings, scene ───────────────────────────────────────────────────────────────────────────────
    def _ready_project(self, pid: int):
        r = self.studio._row(pid)
        if _loads(r["origin"], {}).get("status") in ("importing", "failed"):
            raise StudioError("not_ready", "finish the import first", 409)
        st = self.host._need_ready()
        return r, st

    def _need_media(self, st: dict) -> None:
        """Captures of both views and recordings need relay 1.4.0 (Live Director)."""
        rel = next((x for x in st.get("relays") or [] if x["name"] == (st.get("host") or {}).get("relay")), {})
        ver = tuple(int(x) for x in str(rel.get("version") or "0").split(".")[:3] if x.isdigit())
        if ver < (1, 4, 0):
            raise StudioError("relay_old", "Live Director needs the new home relay: run xbox-relay.ps1 from a new relay kit once "
                                           "(Settings → Xbox console; the pairing stays)", 409)

    def capture(self, pid: int, play: bool = True) -> dict:
        r, st = self._ready_project(pid)
        self._need_media(st)
        s = self.settings(pid)
        return self.host._queue(pid, "unity_capture", {"repo": r["repo"], "branch": r["branch"], "views": s["views"],
                                                       "play": bool(play), "settle": 3, "scene": s["scene"]})

    def record(self, pid: int) -> dict:
        r, st = self._ready_project(pid)
        self._need_media(st)
        s = self.settings(pid)
        return self.host._queue(pid, "unity_record", {"repo": r["repo"], "branch": r["branch"],
                                                      "seconds": s["record_seconds"], "scene": s["scene"]})

    def load_scene(self, pid: int) -> dict:
        r, st = self._ready_project(pid)
        self._need_media(st)
        return self.host._queue(pid, "unity_scene", {"repo": r["repo"], "branch": r["branch"], "scene": self.settings(pid)["scene"]})

    # ── timeline ──────────────────────────────────────────────────────────────────────────────────────────────────
    def timeline(self, pid: int) -> list:
        out = []
        for j in self.db.all("SELECT * FROM xbox_jobs WHERE action IN ('unity_capture','unity_record','unity_try','unity_screenshot') "
                             "ORDER BY id DESC LIMIT 400"):
            params = _loads(j["params"], {})
            if params.get("project_id") != pid:
                continue
            pub = self.host._job(j["id"])
            if j["status"] in ("done", "failed") and not pub["captures"] and not pub["video"] and j["action"] != "unity_try":
                continue
            label = LABELS.get(j["action"], j["action"])
            if params.get("task_id"):
                label += f" · task {params['task_id']}" + (" (asked by the agent)" if params.get("by") == "agent" else
                                                           " (automatic)" if params.get("by") == "auto" else "")
            errors = sum(1 for m in ((pub.get("unity") or {}).get("messages") or []) if m.get("severity") == "error")
            out.append({"job": j["id"], "action": j["action"], "status": j["status"], "ok": pub["ok"], "label": label,
                        "detail": pub["detail"], "created": j["created"], "finished": j["finished"],
                        "captures": pub["captures"], "video": pub["video"], "task_id": params.get("task_id"),
                        "sha": params.get("sha"), "errors": errors})
            if len(out) >= 60:
                break
        return out

    def view(self, pid: int) -> dict:
        p = self.host.project(pid)
        here = p.get("checkout") or {}
        return {"settings": self.settings(pid), "host": p["status"], "checkout": here, "scenes": here.get("scenes") or [],
                "tasks": self.tasks(pid), "timeline": self.timeline(pid), "notes": self.notes(pid)}

    # ── notes to the agent ────────────────────────────────────────────────────────────────────────────────────────
    def notes(self, pid: int) -> list:
        return [dict(n) for n in self.db.all("SELECT * FROM gs_notes WHERE project_id=? ORDER BY id DESC LIMIT 40", (pid,))]

    async def note(self, pid: int, body: dict) -> dict:
        self.studio._row(pid)
        text = str(body.get("text") or "").strip()
        if not 1 <= len(text) <= 4000:
            raise StudioError("invalid", "write a note (up to 4000 characters)")
        tasks = self.tasks(pid)
        tid = body.get("task_id") or next((t["id"] for t in tasks if t["running"]), None) or (tasks[0]["id"] if tasks else None)
        if not tid or not any(t["id"] == int(tid) for t in tasks):
            raise StudioError("no_task", "no agent task works on this game yet: send a request first", 409)
        jid, view = body.get("job_id"), body.get("view")
        if jid is not None:
            try:
                self.host.studio.agent.xbox.capture_path(int(jid), str(view or "game"))
            except Exception:  # noqa: BLE001
                raise StudioError("invalid", "that capture is not available", 404)
            j = self.db.one("SELECT params FROM xbox_jobs WHERE id=?", (int(jid),))
            if not j or _loads(j["params"], {}).get("project_id") != pid:
                raise StudioError("invalid", "that capture belongs to another project", 404)
        x, y = body.get("x"), body.get("y")
        pin = isinstance(x, (int, float)) and isinstance(y, (int, float)) and 0 <= x <= 1 and 0 <= y <= 1
        nid = self.db.x("INSERT INTO gs_notes(project_id,task_id,job_id,view,x,y,text,status,created) VALUES(?,?,?,?,?,?,?,?,?)",
                        (pid, int(tid), int(jid) if jid is not None else None, (view or "game") if jid is not None else None,
                         float(x) if pin else None, float(y) if pin else None, text, "pending", time.time())).lastrowid
        self.db.event("info", "studio", f"director note for task {tid}", project=pid)
        sent = await self.deliver(int(tid))
        row = dict(self.db.one("SELECT * FROM gs_notes WHERE id=?", (nid,)))
        return {"note": row, "sent": sent, "waiting": row["status"] == "pending"}

    @staticmethod
    def _describe(n: dict) -> str:
        where = ""
        if n.get("job_id"):
            where = f" [on capture {n['job_id']}, {n.get('view') or 'game'} view"
            if n.get("x") is not None:
                where += f", at {round(n['x'] * 100)}% from the left and {round(n['y'] * 100)}% from the top"
            where += "]"
        return f"- {n['text']}{where}"

    async def deliver(self, tid: int) -> int:
        """Send the task's waiting notes as one follow-up when its run has ended (the agent reads them itself while it
        runs). Returns how many were sent."""
        pending = [dict(n) for n in self.db.all("SELECT * FROM gs_notes WHERE task_id=? AND status='pending' ORDER BY id", (tid,))]
        if not pending:
            return 0
        agent = self.studio.agent
        t = agent.task(tid) or {}
        if t.get("state") not in FINAL or agent._busy(tid):
            return 0
        att, missing = [], 0
        for n in pending:
            if n.get("job_id") and len(att) < 3:
                try:
                    data = agent.xbox.capture_path(n["job_id"], n.get("view") or "game").read_bytes()
                    row = agent.attachments.save(data, f"director-capture-{n['job_id']}-{n.get('view') or 'game'}.png", "image/png")
                    att.append(row["id"])
                except Exception:  # noqa: BLE001 — the note still goes, without the picture
                    missing += 1
        text = ("The owner (game director) watched the real Unity Editor on their PC and left these notes. Do what they ask "
                "in the game; keep everything else as it is. Pinned positions are relative to the attached captures.\n"
                + "\n".join(self._describe(n) for n in pending))
        if missing:
            text += f"\n({missing} capture(s) could not be attached.)"
        try:
            await agent.message(tid, text, attachments=att)
        except Exception as e:  # noqa: BLE001 — stays pending; the owner sees why
            self.db.event("warning", "studio", f"director notes for task {tid} not sent yet: {str(e)[:160]}")
            return 0
        self.db.x(f"UPDATE gs_notes SET status='sent', delivered=? WHERE id IN ({','.join('?' * len(pending))})",
                  (time.time(), *[n["id"] for n in pending]))
        return len(pending)

    # ── automatic updates (driven by the relay's polls and by the owner opening the view) ─────────────────────────
    async def tick(self, force: bool = False) -> None:
        if not force and time.time() - self._last_tick < TICK_S:
            return
        self._last_tick = time.time()
        if self._lock.locked():
            return
        async with self._lock:
            for pid in [r["id"] for r in self.db.all("SELECT id FROM gs_projects")]:
                tasks = self.tasks(pid)
                for t in tasks:
                    if not t["running"]:
                        await self.deliver(t["id"])
                if not self.settings(pid)["auto"]:
                    continue
                seen = self.db.kv_get(f"studio_director_seen_{pid}", None)
                if seen is None:
                    self._mark_seen(pid)
                    continue
                for t in tasks:
                    key = f"{t['runs']}:{t['ended']}"
                    if t["running"] or seen.get(str(t["id"])) == key:
                        continue
                    seen[str(t["id"])] = key
                    self.db.kv_set(f"studio_director_seen_{pid}", seen)
                    if t["state"] != "done" or self.host.status()["state"] != "ready":
                        continue
                    try:
                        await self.host.try_task(pid, t["id"], capture=True, by="auto")
                    except Exception as e:  # noqa: BLE001 — no change, protected path, busy: logged, never retried
                        self.db.event("info", "studio", f"automatic capture for task {t['id']} skipped: {str(e)[:160]}", project=pid)

    def prompt_note(self, pid: int) -> str:
        if not self.settings(pid)["agent"]:
            return ""
        return ("\nLive Director is on: the owner watches this game from their phone. The real Unity Editor runs on the "
                "owner's PC. After a meaningful visual change (not after every edit), run `nova-director capture`: NOVA "
                "compiles your current change on that PC and saves real Game and Scene view captures in .nova/director/ "
                "for you to open and compare with what you intended. Run `nova-director notes` between steps to read the "
                f"owner's directions and follow them. At most {AGENT_PER_HOUR} captures per hour; compile errors come back "
                "in the command's output. A capture is a look at the game, never proof that it is finished.")

    # ── the agent's side (runner secret; `nova-director` in the agent image) ──────────────────────────────────────
    def _agent_project(self, tid: int) -> int:
        pid = self.project_of(tid)
        if not pid:
            raise StudioError("not_studio", "this task is not linked to a Game Studio project", 404)
        if not self.settings(pid)["agent"]:
            raise StudioError("off", "the owner has not allowed agent captures for this game (Game Studio → Live Director)", 403)
        return pid

    async def agent_capture(self, tid: int) -> dict:
        pid = self._agent_project(tid)
        st = self.host._need_ready()
        self._need_media(st)
        hour = [j for j in self.db.all("SELECT params FROM xbox_jobs WHERE action='unity_try' AND created>?", (time.time() - 3600,))
                if _loads(j["params"], {}).get("task_id") == tid and _loads(j["params"], {}).get("by") == "agent"]
        if len(hour) >= AGENT_PER_HOUR:
            raise StudioError("rate", f"at most {AGENT_PER_HOUR} captures per hour: batch your changes, then capture again", 429)
        return await self.host.try_task(pid, tid, capture=True, by="agent")

    def agent_job(self, tid: int, jid: int) -> dict:
        j = self.db.one("SELECT * FROM xbox_jobs WHERE id=? AND action LIKE 'unity_%'", (jid,))
        params = _loads(j["params"], {}) if j else {}
        if not j or (params.get("task_id") != tid and params.get("project_id") != self.project_of(tid)):
            raise StudioError("not_found", "no such capture job for this task", 404)
        return self.host._job(jid)

    def agent_capture_path(self, tid: int, jid: int, view: str):
        self.agent_job(tid, jid)
        try:
            return self.studio.agent.xbox.capture_path(jid, view)
        except Exception:  # noqa: BLE001
            raise StudioError("not_found", "no capture of that view for this job", 404)

    def agent_notes(self, tid: int) -> dict:
        return {"notes": self._agent_notes(tid)}

    def _agent_notes(self, tid: int) -> list:
        rows = [dict(n) for n in self.db.all("SELECT * FROM gs_notes WHERE task_id=? AND status='pending' ORDER BY id", (tid,))]
        if rows:
            self.db.x(f"UPDATE gs_notes SET status='read', delivered=? WHERE id IN ({','.join('?' * len(rows))})",
                      (time.time(), *[n["id"] for n in rows]))
        return [{"id": n["id"], "text": n["text"], "job_id": n["job_id"], "view": n["view"], "x": n["x"], "y": n["y"],
                 "created": n["created"]} for n in rows]


class SettingsBody(BaseModel):
    auto: bool | None = None
    agent: bool | None = None
    scene: str | None = None
    views: list[str] | None = None
    record_seconds: int | None = None


class NoteBody(BaseModel):
    text: str
    task_id: int | None = None
    job_id: int | None = None
    view: str | None = None
    x: float | None = None
    y: float | None = None


class CaptureBody(BaseModel):
    play: bool = True


class AgentBody(BaseModel):
    task_id: int


def register(app, svc, host, admin, admin_write, call) -> Director:
    from fastapi import Depends
    from fastapi.responses import FileResponse

    def runner_only(request: Request) -> None:          # the agent container's shared secret (as workspace.py)
        secret = svc.ctrl.env.agent_runner_secret
        got = request.headers.get("x-runner-secret", "")
        if not secret or len(secret) < 24 or not hmac.compare_digest(got.encode(), secret.encode()):
            raise HTTPException(401, "runner authentication required")

    d = Director(svc, host)
    svc.director = d

    async def on_poll():
        try:
            await d.tick()
        except Exception as e:  # noqa: BLE001 — never breaks the relay's poll
            svc.db.event("warning", "studio", f"Live Director check failed: {str(e)[:160]}")
    xb = getattr(svc.agent, "xbox", None)
    if xb is not None and hasattr(xb, "poll_hooks"):
        xb.poll_hooks.append(on_poll)
    P = "/autopilot/api/studio/projects/{pid}/director"
    A = "/autopilot/api/agent/director"

    @app.get(P, dependencies=[Depends(admin)])
    async def director_view(pid: int):
        await d.tick()
        return await call(d.view, pid)

    @app.put(P, dependencies=[Depends(admin_write)])
    async def director_settings(pid: int, body: SettingsBody):
        return await call(d.set_settings, pid, body.model_dump(exclude_none=True))

    @app.post(P + "/capture", dependencies=[Depends(admin_write)])
    async def director_capture(pid: int, body: CaptureBody):
        return await call(d.capture, pid, body.play)

    @app.post(P + "/record", dependencies=[Depends(admin_write)])
    async def director_record(pid: int):
        return await call(d.record, pid)

    @app.post(P + "/scene", dependencies=[Depends(admin_write)])
    async def director_scene(pid: int):
        return await call(d.load_scene, pid)

    @app.post(P + "/notes", dependencies=[Depends(admin_write)])
    async def director_note(pid: int, body: NoteBody):
        return await call(d.note, pid, body.model_dump(exclude_none=True))

    @app.post(A + "/capture", dependencies=[Depends(runner_only)])
    async def agent_capture(body: AgentBody):
        return await call(d.agent_capture, body.task_id)

    @app.get(A + "/jobs/{jid}", dependencies=[Depends(runner_only)])
    async def agent_job(jid: int, task_id: int):
        return await call(d.agent_job, task_id, jid)

    @app.get(A + "/jobs/{jid}/capture/{view}", dependencies=[Depends(runner_only)])
    async def agent_job_capture(jid: int, view: str, task_id: int):
        res = await call(d.agent_capture_path, task_id, jid, view)
        return FileResponse(res, media_type="image/png") if not hasattr(res, "status_code") else res

    @app.get(A + "/notes", dependencies=[Depends(runner_only)])
    async def agent_notes(task_id: int):
        return await call(d.agent_notes, task_id)

    return d
