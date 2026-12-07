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
* Live values: while the owner plays in the Editor, "Change it now" turns one sentence into value changes (one small
  model call that may only pick from the game's own editable values, validated here) and applies them to the running
  game within seconds through the NOVA kit's Editor link. Nothing is compiled; "Keep" records them as Game Studio edits.
* The owner's game is never interrupted: while Unity is in Play Mode, automatic and agent captures wait.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import math
import re
import time

from fastapi import HTTPException, Request
from pydantic import BaseModel

from .gamestudio import StudioError, _loads

FINAL = ("done", "failed", "cancelled", "timeout", "over_budget")
PLAYTEST_PER_HOUR = 12       # agent playtests (compile + tests + metrics on the owner's PC) per task and hour
AGENT_PER_HOUR = 6           # agent-requested compile + capture cycles per task and hour
TICK_S = 15
SCHEMA = """
CREATE TABLE IF NOT EXISTS gs_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, task_id INTEGER NOT NULL, job_id INTEGER,
  view TEXT, x REAL, y REAL, text TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, delivered REAL
);
CREATE INDEX IF NOT EXISTS gs_notes_task ON gs_notes(task_id, status);
"""
DEFAULTS = {"auto": False, "agent": False, "scene": "", "views": ["game", "scene"], "record_seconds": 8, "fill": True}
LIVE_TTL = 120               # seconds the game's list of editable values is reused
LIVE_SYSTEM = (
    "You change values in a Unity game that is running right now. The owner says what they want; you may ONLY use the "
    "editable values listed (by their index i). Answer with JSON only: "
    '{"changes":[{"i":<index>,"value":<new value>}],"say":"<one short sentence in the owner\'s language>"}. '
    "Numbers stay within min/max; colors are [r,g,b,a] from 0 to 1; enums use one of opt. Change as few values as "
    "needed (at most 10). If nothing listed fits, return no changes and say what would need a code change instead.")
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
        if "fill" in body:
            cur["fill"] = bool(body["fill"])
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

    def _need_relay(self, st: dict, ver: tuple, what: str) -> None:
        rel = next((x for x in st.get("relays") or [] if x["name"] == (st.get("host") or {}).get("relay")), {})
        if tuple(int(x) for x in str(rel.get("version") or "0").split(".")[:3] if x.isdigit()) < ver:
            raise StudioError("relay_old", f"{what} needs the new home relay: run xbox-relay.ps1 from a new relay kit once "
                                           "(Settings → Xbox console; the pairing stays)", 409)

    def _fast(self) -> None:
        xb = getattr(self.studio.agent, "xbox", None)
        if xb is not None:
            xb.fast_until = time.time() + 120            # the relay answers within seconds while this runs

    def start_game(self, pid: int) -> dict:
        """One button: open Unity on the playable scene when needed, bring it to the front and play."""
        r, st = self._ready_project(pid)
        self._need_relay(st, (1, 5, 0), "Start game")
        s = self.settings(pid)
        self._fast()
        return self.host._queue(pid, "unity_start", {"repo": r["repo"], "branch": r["branch"], "scene": s["scene"],
                                                     "maximize": bool(s["fill"])})

    def close_unity(self, pid: int) -> dict:
        r, st = self._ready_project(pid)
        self._need_relay(st, (1, 5, 0), "Close Unity")
        self._fast()
        return self.host._queue(pid, "unity_close", {"repo": r["repo"], "branch": r["branch"]})

    def load_scene(self, pid: int) -> dict:
        r, st = self._ready_project(pid)
        self._need_media(st)
        return self.host._queue(pid, "unity_scene", {"repo": r["repo"], "branch": r["branch"], "scene": self.settings(pid)["scene"]})

    # ── timeline ──────────────────────────────────────────────────────────────────────────────────────────────────
    def playtests(self, pid: int) -> list:
        """Recent playtests in the owner's Editor: the agent's own and NOVA's verification ones."""
        out = []
        for j in self.db.all("SELECT * FROM xbox_jobs WHERE action='unity_playtest' ORDER BY id DESC LIMIT 200"):
            params = _loads(j["params"], {})
            if params.get("project_id") != pid:
                continue
            pub = self.host._job(j["id"])
            tests = (pub.get("unity") or {}).get("tests") or {}
            out.append({"job": j["id"], "status": j["status"], "ok": pub["ok"], "detail": pub["detail"],
                        "task_id": params.get("task_id"), "by": params.get("by") or "", "created": j["created"],
                        "shots": pub.get("shots") or [], "metrics": len(pub.get("metrics") or {}),
                        "failed": sum(len(t.get("Failed") or []) for t in tests.values())})
            if len(out) >= 8:
                break
        return out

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
        xb = getattr(self.studio.agent, "xbox", None)
        if xb is not None:
            xb.fast_until = time.time() + 120            # the panel is open: the relay answers within seconds
        p = self.host.project(pid)
        here = p.get("checkout") or {}
        return {"settings": self.settings(pid), "host": p["status"], "checkout": here, "scenes": here.get("scenes") or [],
                "tasks": self.tasks(pid), "timeline": self.timeline(pid), "notes": self.notes(pid),
                "playtests": self.playtests(pid),
                "live": (self.db.kv_get(f"studio_live_log_{pid}", []) or [])[:20],
                "control": next(({k: j[k] for k in ("id", "action", "status", "ok", "detail", "created")} for j in p.get("jobs") or []
                                 if j["action"] in ("unity_start", "unity_close", "unity_play", "unity_stop", "unity_open")), None)}

    # ── live values while the owner plays ─────────────────────────────────────────────────────────────────────────
    async def _wait_job(self, jid: int, timeout: float, interval: float = 0.25) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            j = self.db.one("SELECT status FROM xbox_jobs WHERE id=?", (jid,))
            if j and j["status"] in ("done", "failed", "expired"):
                break
            await asyncio.sleep(interval)
        return self.host._job(jid)

    async def _live(self, pid: int, cmds: list, timeout: float = 25) -> dict:
        r, st = self._ready_project(pid)
        rel = next((x for x in st.get("relays") or [] if x["name"] == (st.get("host") or {}).get("relay")), {})
        if tuple(int(x) for x in str(rel.get("version") or "0").split(".")[:3] if x.isdigit()) < (1, 5, 0):
            raise StudioError("relay_old", "live values need the new home relay: run xbox-relay.ps1 from a new relay kit once", 409)
        here = self._here(pid)
        if not here.get("link"):
            raise StudioError("not_playing", "press Play in Unity first: live values change the game while it runs in the Editor"
                              + ("" if not here.get("playing") else " (this project has no NOVA link yet: it needs the NOVA kit)"), 409)
        xb = getattr(self.studio.agent, "xbox", None)
        if xb is not None:
            xb.fast_until = time.time() + 120
        job = self.host._queue(pid, "unity_live", {"repo": r["repo"], "branch": r["branch"], "cmds": cmds, "timeout": 8})
        done = await self._wait_job(job["id"], timeout)
        if done["status"] not in ("done", "failed"):
            raise StudioError("timeout", "the PC did not answer in time (relay busy or offline)", 504)
        return done

    async def tunables(self, pid: int, fresh: bool = False) -> list:
        cache = self.db.kv_get(f"studio_live_tunables_{pid}", {}) or {}
        if not fresh and cache.get("items") and time.time() - cache.get("at", 0) < LIVE_TTL:
            return cache["items"]
        done = await self._live(pid, [{"cmd": "tunables", "args": []}])
        live = done.get("live") or [{}]
        if not live[0].get("ok"):
            raise StudioError("live_failed", "the game did not list its values: " + (live[0].get("error") or done["detail"]), 502)
        items = [x for x in (live[0].get("result") or []) if isinstance(x, dict) and x.get("id") and x.get("key")][:300]
        self.db.kv_set(f"studio_live_tunables_{pid}", {"at": time.time(), "items": items})
        return items

    @staticmethod
    def _coerce(item: dict, value):
        """A value the game accepts for this editable item, or None (clamped to its range like the game itself)."""
        t = item.get("type")
        lo = item.get("min") if isinstance(item.get("min"), (int, float)) else -math.inf
        hi = item.get("max") if isinstance(item.get("max"), (int, float)) else math.inf
        if t in ("float", "int"):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return None
            v = min(max(float(value), lo), hi)
            return float(round(v)) if t == "int" else round(v, 4)
        if t == "bool":
            return value if isinstance(value, bool) else None
        if t == "enum":
            return value if isinstance(value, str) and value in (item.get("options") or []) else None
        if t == "color":
            if not isinstance(value, list) or len(value) not in (3, 4) or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value):
                return None
            c = [min(max(float(x), 0.0), 16.0) for x in value]
            return c + [1.0] if len(c) == 3 else c
        return None

    async def _ask(self, text: str, items: list) -> tuple[list, str]:
        router = getattr(self.studio.agent, "router", None)
        if router is None:
            raise StudioError("unavailable", "no model is configured for live changes", 503)
        listing = [{"i": i, "o": x.get("object"), "l": x.get("label"), "k": x.get("key"), "c": x.get("category"), "t": x.get("type"),
                    **({"min": x["min"]} if "min" in x else {}), **({"max": x["max"]} if "max" in x else {}),
                    **({"opt": x["options"]} if x.get("options") else {}), "v": x.get("value")} for i, x in enumerate(items)]
        body = {"model": "vellur-chat", "stream": False, "max_tokens": 700, "messages": [
            {"role": "system", "content": LIVE_SYSTEM},
            {"role": "user", "content": "Editable values:\n" + json.dumps(listing, separators=(",", ":")) + "\n\nOwner: " + text}]}
        try:
            resp = await router.handle("POST", "chat/completions", "", {}, json.dumps(body).encode(), "director")
            data = b"".join([c async for c in resp.stream]) if resp.stream is not None else (resp.content or b"")
        except Exception as e:  # noqa: BLE001
            raise StudioError("model", f"the model could not be reached ({e.__class__.__name__})", 502)
        try:
            answer = str(json.loads(data)["choices"][0]["message"].get("content") or "") if resp.status == 200 else ""
            m = re.search(r"\{.*\}", answer, flags=re.S)
            parsed = json.loads(m.group(0)) if m else {}
        except (ValueError, KeyError, IndexError, TypeError):
            parsed = {}
        if resp.status != 200 or not isinstance(parsed, dict):
            raise StudioError("model", "the model did not answer with changes; try again or send it to the agent", 502)
        changes = []
        for c in (parsed.get("changes") or [])[:10] if isinstance(parsed.get("changes"), list) else []:
            i = c.get("i") if isinstance(c, dict) else None
            if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(items):
                continue
            v = self._coerce(items[i], c.get("value"))
            if v is not None and all(x["i"] != i for x in changes):
                changes.append({"i": i, "value": v})
        return changes, str(parsed.get("say") or "")[:300]

    async def live(self, pid: int, text: str) -> dict:
        text = (text or "").strip()
        if not 1 <= len(text) <= 1000:
            raise StudioError("invalid", "say what to change (up to 1000 characters)")
        items = await self.tunables(pid)
        if not items:
            raise StudioError("no_values", "this game has no editable values yet: send the change to the agent instead", 409)
        changes, say = await self._ask(text, items)
        entry = {"at": time.time(), "text": text, "say": say, "changes": [], "kept": False}
        if changes:
            done = await self._live(pid, [{"cmd": "set", "args": [items[c["i"]]["id"], items[c["i"]]["key"], c["value"]]} for c in changes])
            replies = done.get("live") or []
            for n, c in enumerate(changes):
                it, rep_ = items[c["i"]], (replies[n] if n < len(replies) else {})
                res = rep_.get("result") if isinstance(rep_.get("result"), dict) else {}
                entry["changes"].append({"id": it["id"], "key": it["key"], "object": it.get("object"), "label": it.get("label"),
                                         "category": it.get("category") or "gameplay", "before": res.get("previous", it.get("value")),
                                         "after": res.get("value", c["value"]), "ok": bool(rep_.get("ok")), "error": rep_.get("error") or ""})
            self.db.kv_set(f"studio_live_tunables_{pid}", {})          # values changed: list them again next time
        log = [entry] + (self.db.kv_get(f"studio_live_log_{pid}", []) or [])
        self.db.kv_set(f"studio_live_log_{pid}", log[:30])
        self.db.event("info", "studio", f"live change: {len([c for c in entry['changes'] if c['ok']])} value(s)", project=pid)
        return entry

    async def undo_live(self, pid: int, index: int) -> dict:
        log = self.db.kv_get(f"studio_live_log_{pid}", []) or []
        if not 0 <= index < len(log):
            raise StudioError("not_found", "no such live change", 404)
        ok = [c for c in log[index]["changes"] if c["ok"] and c.get("before") is not None]
        if not ok:
            raise StudioError("nothing", "nothing to undo", 409)
        done = await self._live(pid, [{"cmd": "set", "args": [c["id"], c["key"], c["before"]]} for c in ok])
        log[index]["undone"] = True
        self.db.kv_set(f"studio_live_log_{pid}", log)
        return {"undone": sum(1 for x in done.get("live") or [] if x.get("ok")), "entry": log[index]}

    def keep_live(self, pid: int, index: int) -> dict:
        """Record a live change as Game Studio edits (applied in every build once saved), protection included."""
        log = self.db.kv_get(f"studio_live_log_{pid}", []) or []
        if not 0 <= index < len(log):
            raise StudioError("not_found", "no such live change", 404)
        kept = 0
        for c in log[index]["changes"]:
            if not c["ok"] or log[index].get("undone"):
                continue
            cat = c.get("category") if c.get("category") in ("world", "visual", "materials", "character", "physics", "camera", "gameplay", "ui") else "gameplay"
            self.studio.apply(pid, {"kind": "prop", "id": c["id"], "key": c["key"], "value": c["after"], "previous": c.get("before"),
                                    "category": cat})
            kept += 1
        log[index]["kept"] = True
        self.db.kv_set(f"studio_live_log_{pid}", log)
        return {"kept": kept, "project": self.studio.project(pid)}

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
                if not self.settings(pid)["auto"] or self._playing(pid):
                    continue                     # the owner is playing: automatic captures wait until they stop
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
                "in the command's output. A capture is a look at the game, never proof that it is finished.\n"
                "You can also TEST in that real Editor: `nova-director playtest` compiles your change there, runs your "
                "EditMode/PlayMode tests (NovaBot drives a virtual Xbox controller; NovaPlaytest.Capture takes named "
                "captures; NovaMetrics measures frame time, physics stability and your own game metrics) and prints "
                "failures, Console errors and every nova-game.json target. Use the `nova-unity-playtest` skill. Iterate "
                f"until the targets hold (at most {PLAYTEST_PER_HOUR} playtests per hour). NOVA's verification runs the "
                "same playtest itself and judges only its own result.")

    # ── the agent's side (runner secret; `nova-director` in the agent image) ──────────────────────────────────────
    def _here(self, pid: int) -> dict:
        r = self.db.one("SELECT repo FROM gs_projects WHERE id=?", (pid,))
        host = self.host.status().get("host") or {}
        return ((host.get("projects") or {}).get(r["repo"]) or {}) if r else {}

    def _playing(self, pid: int) -> bool:
        return bool(self._here(pid).get("playing"))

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
        if self._playing(pid):
            raise StudioError("playing", "the owner is playing the game in Unity right now; capture again in a few minutes", 409)
        hour = [j for j in self.db.all("SELECT params FROM xbox_jobs WHERE action='unity_try' AND created>?", (time.time() - 3600,))
                if _loads(j["params"], {}).get("task_id") == tid and _loads(j["params"], {}).get("by") == "agent"]
        if len(hour) >= AGENT_PER_HOUR:
            raise StudioError("rate", f"at most {AGENT_PER_HOUR} captures per hour: batch your changes, then capture again", 429)
        return await self.host.try_task(pid, tid, capture=True, by="agent")

    async def agent_playtest(self, tid: int, body: dict) -> dict:
        """The agent runs its tests in the owner's real Unity Editor (owner switch "Let the agent capture and test")."""
        pid = self._agent_project(tid)
        st = self.host._need_ready()
        self._need_relay(st, (1, 6, 0), "Agent playtests")
        if self._playing(pid):
            raise StudioError("playing", "the owner is playing the game in Unity right now; playtest again in a few minutes", 409)
        hour = [j for j in self.db.all("SELECT params FROM xbox_jobs WHERE action='unity_playtest' AND created>?", (time.time() - 3600,))
                if _loads(j["params"], {}).get("task_id") == tid and _loads(j["params"], {}).get("by") == "playtest"]
        if len(hour) >= PLAYTEST_PER_HOUR:
            raise StudioError("rate", f"at most {PLAYTEST_PER_HOUR} playtests per hour: batch your changes, then test again", 429)
        pt = playtest_params(body)
        self._fast()
        return await self.host.try_task(pid, tid, by="playtest", playtest=pt)

    def agent_shot_path(self, tid: int, jid: int, name: str):
        self.agent_job(tid, jid)
        try:
            return self.studio.agent.xbox.shot_path(jid, name)
        except Exception:  # noqa: BLE001
            raise StudioError("not_found", "no such capture for this job", 404)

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


def playtest_params(body: dict) -> dict:
    ftype = str(body.get("filter_type") or ("regex" if body.get("filter") else "all"))
    if ftype not in ("all", "regex", "class", "exact", "assembly"):
        raise StudioError("invalid", "filter_type must be all, regex, class, exact or assembly")
    filt = str(body.get("filter") or "")
    if ftype != "all" and not re.match(r"^[A-Za-z0-9_.*^$|()\[\]+?\\ -]{1,200}$", filt):
        raise StudioError("invalid", "the test filter may contain letters, digits, spaces and regex symbols only")
    modes = [m for m in (body.get("modes") or ["EditMode", "PlayMode"]) if m in ("EditMode", "PlayMode")] or ["PlayMode"]
    timeout = max(60, min(1500, int(body.get("timeout") or 900)))
    return {"filter_type": ftype, "filter": filt, "modes": modes, "timeout": timeout}


class PlaytestBody(BaseModel):
    task_id: int
    filter_type: str | None = None
    filter: str | None = None
    modes: list[str] | None = None
    timeout: int | None = None


class SettingsBody(BaseModel):
    auto: bool | None = None
    agent: bool | None = None
    scene: str | None = None
    views: list[str] | None = None
    record_seconds: int | None = None
    fill: bool | None = None


class NoteBody(BaseModel):
    text: str
    task_id: int | None = None
    job_id: int | None = None
    view: str | None = None
    x: float | None = None
    y: float | None = None


class LiveBody(BaseModel):
    text: str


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

    @app.post(P + "/start", dependencies=[Depends(admin_write)])
    async def director_start(pid: int):
        return await call(d.start_game, pid)

    @app.post(P + "/close", dependencies=[Depends(admin_write)])
    async def director_close(pid: int):
        return await call(d.close_unity, pid)

    @app.post(P + "/live", dependencies=[Depends(admin_write)])
    async def director_live(pid: int, body: LiveBody):
        return await call(d.live, pid, body.text)

    @app.post(P + "/live/{index}/undo", dependencies=[Depends(admin_write)])
    async def director_live_undo(pid: int, index: int):
        return await call(d.undo_live, pid, index)

    @app.post(P + "/live/{index}/keep", dependencies=[Depends(admin_write)])
    async def director_live_keep(pid: int, index: int):
        return await call(d.keep_live, pid, index)

    @app.post(P + "/notes", dependencies=[Depends(admin_write)])
    async def director_note(pid: int, body: NoteBody):
        return await call(d.note, pid, body.model_dump(exclude_none=True))

    @app.post(A + "/capture", dependencies=[Depends(runner_only)])
    async def agent_capture(body: AgentBody):
        return await call(d.agent_capture, body.task_id)

    @app.post(A + "/playtest", dependencies=[Depends(runner_only)])
    async def agent_playtest(body: PlaytestBody):
        return await call(d.agent_playtest, body.task_id, body.model_dump(exclude_none=True))

    @app.get(A + "/jobs/{jid}/shot/{name}", dependencies=[Depends(runner_only)])
    async def agent_job_shot(jid: int, name: str, task_id: int):
        res = await call(d.agent_shot_path, task_id, jid, name)
        return FileResponse(res, media_type="image/png") if not hasattr(res, "status_code") else res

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
