"""NOVA Service Desk: durable requests (tickets) on top of agent executions.

A ticket is the owner's objective. An execution is one agent attempt (an `AgentManager` task, possibly continued over
several runs in the same OpenCode session). A ticket keeps every execution, revision, decision and comment.

Lifecycle (owner-facing):
    new → queued → in_progress → ready_for_review → resolved → closed
                       │               │   ▲
                       ▼               ▼   │ (revision runs)
                 waiting_input    revision_requested
    any open state → cancelled;  resolved/closed/cancelled → reopened (waiting_input)

The ticket status is stored and moved only through validated transitions with a persistent history. Execution state
is *reconciled* into it on read (a run that ended moves in_progress → ready_for_review or waiting_input); owner
decisions (resolved, closed, cancelled) are never overwritten by execution state. A failed execution does not fail
the ticket: it waits for input (retry, revise, or cancel).

Revisions continue the same agent session when the runtime can (`AgentManager.message`), otherwise a new execution
starts with the previous objective, feedback and result summary transferred as context. The mode is recorded.

Migration: tasks created before tickets existed get one ticket each (additive; the tasks table is never changed).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Optional

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .agent import FINAL, AgentError, AgentManager
from .visual_critic import CriticConfig

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  type TEXT NOT NULL DEFAULT 'development',
  profile TEXT NOT NULL DEFAULT 'development',
  project TEXT NOT NULL DEFAULT '',
  repo TEXT NOT NULL DEFAULT '',
  base TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT 'vellur-coder',
  priority TEXT NOT NULL DEFAULT 'normal',
  acceptance TEXT NOT NULL DEFAULT '',
  budget_usd REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'new',
  revision INTEGER NOT NULL DEFAULT 0,
  resolution TEXT NOT NULL DEFAULT '',
  legacy INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  resolved_at REAL,
  closed_at REAL
);
CREATE INDEX IF NOT EXISTS tickets_updated ON tickets(updated DESC);
CREATE TABLE IF NOT EXISTS ticket_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL,
  task_id INTEGER NOT NULL,
  revision INTEGER NOT NULL DEFAULT 0,
  mode TEXT NOT NULL DEFAULT 'new',
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ticket_runs_ticket ON ticket_runs(ticket_id, id);
CREATE INDEX IF NOT EXISTS ticket_runs_task ON ticket_runs(task_id);
CREATE TABLE IF NOT EXISTS ticket_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL,
  ts REAL NOT NULL,
  kind TEXT NOT NULL,
  actor TEXT NOT NULL DEFAULT 'owner',
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ticket_events_ticket ON ticket_events(ticket_id, id);
"""

STATUSES = ("new", "queued", "in_progress", "waiting_input", "ready_for_review", "revision_requested",
            "resolved", "closed", "cancelled")
OPEN = ("new", "queued", "in_progress", "waiting_input", "ready_for_review", "revision_requested")
WORKING = ("queued", "in_progress", "revision_requested")
DECIDED = ("resolved", "closed", "cancelled")

# Allowed transitions (from → to). Everything else is refused and nothing changes.
TRANSITIONS: dict[str, set[str]] = {
    "new": {"queued", "in_progress", "waiting_input", "cancelled"},
    "queued": {"in_progress", "waiting_input", "ready_for_review", "cancelled"},
    "in_progress": {"ready_for_review", "waiting_input", "cancelled"},
    "waiting_input": {"in_progress", "queued", "revision_requested", "resolved", "closed", "cancelled"},
    "ready_for_review": {"resolved", "revision_requested", "in_progress", "closed", "cancelled"},
    "revision_requested": {"in_progress", "queued", "waiting_input", "ready_for_review", "cancelled"},
    "resolved": {"closed", "revision_requested", "waiting_input"},
    "closed": {"waiting_input"},
    "cancelled": {"waiting_input"},
}

TYPES = {
    "development": "Software development",
    "bug": "Bug fix",
    "feature": "Feature",
    "design": "UI / UX design",
    "research": "Research",
    "infrastructure": "Infrastructure",
    "3d": "3D modelling",
    "creative": "Creative production",
    "general": "General assistance",
    "analysis": "Application analysis",
    "xbox": "Xbox game",
}

# Agent profiles are real differences in instructions and default model, not just labels.
PROFILES: dict[str, dict[str, Any]] = {
    "development": {"label": "Development agent", "model": "vellur-coder",
                    "brief": "Implement the change in the repository, run the project's tests, and report what changed."},
    "research": {"label": "Research agent", "model": "vellur-max",
                 "brief": "Research the question and write a clear report to REPORT.md with sources and a recommendation. "
                          "Do not change application code unless the owner asks for it."},
    "creative": {"label": "Creative agent", "model": "vellur-coder",
                 "brief": "Produce the visual or creative result. Take desktop and mobile screenshots of any page you "
                          "build and judge them visually before reporting."},
    "3d": {"label": "3D agent", "model": "vellur-coder",
           "brief": "Work on editable 3D sources (glTF/OBJ or Three.js scenes, Blender scripts when available). Keep "
                    "results editable, never replace them with flat images. Export a .glb and describe what changed."},
    "infrastructure": {"label": "Infrastructure agent", "model": "vellur-coder",
                       "brief": "Change configuration and scripts only inside the repository. Never contact production "
                                "systems. Explain every operational step the owner must run themselves."},
    "analysis": {"label": "Application analysis agent", "model": "vellur-coder", "tools": ["rea"],
                 "brief": "Investigate the authorized target with REA, record evidence in .nova/evidence/, explain the "
                          "mechanism with its limitations, then build an original implementation only if the request asks."},
    "xbox": {"label": "Xbox game agent", "model": "vellur-coder",
             "brief": "Build a native Xbox game (UWP, Direct3D 11, controller) with nova-xbox, never a browser game. "
                      "Keep gameplay deterministic and covered by headless tests; NOVA builds, signs and deploys it."},
    "review": {"label": "Review agent", "model": "vellur-max",
               "brief": "Review the code and report findings ordered by severity in REVIEW.md. Do not change files."},
}
# Profiles that may add REA analysis when the owner names an authorized target (porting a game they may analyse:
# study the original first, then build an original native version; docs/GAMECRAFT.md).
REA_COMPOSABLE = {"xbox"}
TYPE_PROFILE = {"development": "development", "bug": "development", "feature": "development", "design": "creative",
                "research": "research", "infrastructure": "infrastructure", "3d": "3d", "creative": "creative",
                "general": "development", "analysis": "analysis", "xbox": "xbox"}
PRIORITIES = ("low", "normal", "high", "urgent")
RUNNING = ("queued", "running", "working", "started", "publishing", "cancelling")


class TicketError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def number(tid: int) -> str:
    return f"NOVA-{tid:04d}"


def _title_from(text: str) -> str:
    first = re.sub(r"\s+", " ", (text or "").strip().splitlines()[0] if (text or "").strip() else "").strip()
    first = re.sub(r"^#+\s*", "", first)
    return (first[:77] + "…") if len(first) > 80 else (first or "Untitled request")


def _human_failure(task: dict) -> str:
    raw, state = str(task.get("error") or ""), str(task.get("state") or "")
    if state == "timeout":
        return "the run hit its time limit"
    if state == "over_budget":
        return "the run stopped at its cost limit"
    if state == "cancelled":
        return "the run was stopped"
    if re.search(r"code -9\b|137|out of memory", raw, re.I):
        return "the agent workspace ran out of memory"
    if re.search(r"unreachable|ReadError|ConnectError", raw):
        return "the agent workspace could not be reached"
    return "the run stopped before finishing"


class Tickets:
    def __init__(self, agent: AgentManager):
        self.agent, self.db, self.router = agent, agent.db, agent.router
        for stmt in SCHEMA.strip().split(";"):
            if stmt.strip():
                self.db.x(stmt)
        cols = {r["name"] for r in self.db.all("PRAGMA table_info(tickets)")}
        if "options" not in cols:      # added with application analysis (additive)
            self.db.x("ALTER TABLE tickets ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")

    # ── persistence helpers ─────────────────────────────────────────────────────────────────────
    def _event(self, tid: int, kind: str, actor: str = "owner", **data: Any) -> None:
        self.db.x("INSERT INTO ticket_events(ticket_id,ts,kind,actor,data) VALUES(?,?,?,?,?)",
                  (tid, time.time(), kind, actor, json.dumps(data, default=str)))
        self.db.x("UPDATE tickets SET updated=? WHERE id=?", (time.time(), tid))

    def _row(self, tid: int) -> dict:
        row = self.db.one("SELECT * FROM tickets WHERE id=?", (tid,))
        if not row:
            raise TicketError("not_found", "unknown request", 404)
        return row

    def _move(self, tid: int, to: str, actor: str = "owner", reason: str = "") -> dict:
        row = self._row(tid)
        frm = row["status"]
        if frm == to:
            return row
        if to not in TRANSITIONS.get(frm, set()):
            raise TicketError("invalid_transition", f"a request that is {frm.replace('_', ' ')} cannot become "
                                                    f"{to.replace('_', ' ')}", 409)
        now = time.time()
        sets, args = ["status=?", "updated=?"], [to, now]
        if to == "resolved":
            sets.append("resolved_at=?")
            args.append(now)
        if to == "closed":
            sets.append("closed_at=?")
            args.append(now)
        if to == "waiting_input" and frm in DECIDED:
            sets += ["resolved_at=NULL", "closed_at=NULL"]
        # Compare-and-set: a concurrent change makes this update a no-op instead of a lost transition.
        cur = self.db.x(f"UPDATE tickets SET {', '.join(sets)} WHERE id=? AND status=?", (*args, tid, frm))
        if cur.rowcount != 1:
            raise TicketError("conflict", "the request changed meanwhile; reload and try again", 409)
        self._event(tid, "status", actor, frm=frm, to=to, reason=reason)
        return self._row(tid)

    def _runs(self, tid: int) -> list[dict]:
        return self.db.all("SELECT * FROM ticket_runs WHERE ticket_id=? ORDER BY id", (tid,))

    def _latest_task(self, tid: int) -> Optional[dict]:
        runs = self._runs(tid)
        return self.agent.task(runs[-1]["task_id"]) if runs else None

    # ── migration of tasks created before tickets ───────────────────────────────────────────────
    def backfill(self) -> int:
        rows = self.db.all("SELECT t.* FROM tasks t LEFT JOIN ticket_runs r ON r.task_id=t.id WHERE r.id IS NULL "
                           "ORDER BY t.id")
        for t in rows:
            state = t["state"]
            status = ("in_progress" if state in RUNNING else "ready_for_review" if state == "done"
                      else "cancelled" if state == "cancelled" else "waiting_input")
            cur = self.db.x("INSERT INTO tickets(title,description,type,profile,project,repo,base,model,status,revision,"
                            "legacy,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (_title_from(t["prompt"]), t["prompt"], "development", "development", t["repo"] or "",
                             t["repo"] or "", t["base"] or "", t["model"] or "vellur-coder", status, 1, 1,
                             t["created"], t["updated"]))
            tid = cur.lastrowid
            self.db.x("INSERT INTO ticket_runs(ticket_id,task_id,revision,mode,created) VALUES(?,?,?,?,?)",
                      (tid, t["id"], 1, "migrated", t["created"]))
            self.db.x("INSERT INTO ticket_events(ticket_id,ts,kind,actor,data) VALUES(?,?,?,?,?)",
                      (tid, t["created"], "migrated", "system", json.dumps({"task_id": t["id"]})))
        return len(rows)

    # ── reconciliation of execution state into the ticket status ────────────────────────────────
    def reconcile(self, tid: int) -> dict:
        row = self._row(tid)
        task = self._latest_task(tid)
        if not task or row["status"] in DECIDED:
            return row
        state = task["state"]
        try:
            if state in RUNNING:
                if row["status"] in ("new", "queued", "revision_requested", "waiting_input", "ready_for_review"):
                    return self._move(tid, "in_progress", "system", "the agent is working")
            elif state in FINAL and row["status"] in WORKING:
                if state == "done":
                    return self._move(tid, "ready_for_review", "system", "the agent finished; your review is needed")
                return self._move(tid, "waiting_input", "system", f"{_human_failure(task)}; retry, revise or cancel")
        except TicketError:
            pass
        return self._row(tid)

    # ── views ───────────────────────────────────────────────────────────────────────────────────
    def _summary(self, row: dict, task: Optional[dict] = None) -> dict:
        runs = self._runs(row["id"])
        costs = [self.router.tag_cost(f"task:{r['task_id']}") for r in {r["task_id"]: r for r in runs}.values()]
        task = task if task is not None else (self.agent.task(runs[-1]["task_id"]) if runs else None)
        status = row["status"]
        action = {"ready_for_review": "Review the result", "waiting_input": "Your input is needed",
                  "new": "Start the work"}.get(status, "")
        return {
            **row, "number": number(row["id"]), "type_label": TYPES.get(row["type"], row["type"]),
            "profile_label": PROFILES.get(row["profile"], {}).get("label", row["profile"]),
            "cost_usd": round(sum(costs), 4), "executions": len({r["task_id"] for r in runs}),
            "task_id": runs[-1]["task_id"] if runs else None,
            "execution": ({k: task.get(k) for k in ("id", "state", "outcome", "files_changed", "pr_url", "error",
                                                    "runs", "model", "effective_model", "started", "ended")} if task else None),
            "owner_action": action,
            "options": json.loads(row.get("options") or "{}"),
            "budget_left_usd": (round(row["budget_usd"] - sum(costs), 4) if row["budget_usd"] else None),
        }

    def list(self, limit: int = 200) -> list[dict]:
        self.backfill()
        out = []
        for row in self.db.all("SELECT id FROM tickets ORDER BY updated DESC LIMIT ?", (limit,)):
            out.append(self._summary(self.reconcile(row["id"])))
        return out

    def detail(self, tid: int) -> dict:
        row = self.reconcile(tid)
        runs = self._runs(tid)
        executions = []
        for r in runs:
            t = self.agent.task(r["task_id"]) or {}
            executions.append({"task_id": r["task_id"], "revision": r["revision"], "mode": r["mode"],
                               "created": r["created"], "state": t.get("state"), "outcome": t.get("outcome"),
                               "cost_usd": round(self.router.tag_cost(f"task:{r['task_id']}"), 4),
                               "model": t.get("model")})
        events = [{**e, "data": json.loads(e["data"] or "{}")}
                  for e in self.db.all("SELECT * FROM ticket_events WHERE ticket_id=? ORDER BY id", (tid,))]
        return {**self._summary(row), "runs": executions, "events": events,
                "allowed": sorted(TRANSITIONS.get(row["status"], set()))}

    # ── commands ────────────────────────────────────────────────────────────────────────────────
    def _prompt(self, row: dict, extra: str = "") -> str:
        profile = PROFILES.get(row["profile"], PROFILES["development"])
        parts = [row["description"].strip() or row["title"]]
        tail = self._prompt_tail(row, profile, extra)
        room = 20000 - len(tail) - 2
        if len(parts[0]) > room:            # never silently drop the acceptance criteria or the expected output
            parts[0] = parts[0][:max(0, room - 90)] + "\n[… the description was shortened to fit; criteria below are complete]"
        return (parts[0] + "\n\n" + tail)[:20000] if tail else parts[0][:20000]

    def _prompt_tail(self, row: dict, profile: dict, extra: str) -> str:
        parts = []
        if row["acceptance"].strip():
            parts.append("Acceptance criteria (the owner checks these):\n" + row["acceptance"].strip())
        parts.append(f"Request {number(row['id'])} · {TYPES.get(row['type'], row['type'])}. {profile['brief']}")
        expected = (json.loads(row.get("options") or "{}").get("analysis") or {}).get("expected")
        if expected:
            parts.append(f"Expected output: {expected}")
        if extra:
            parts.append(extra)
        return "\n\n".join(parts)

    def _check_budget(self, row: dict, override: bool) -> None:
        if row["budget_usd"] and not override:
            spent = sum(self.router.tag_cost(f"task:{r['task_id']}") for r in self._runs(row["id"]))
            if spent >= row["budget_usd"]:
                raise TicketError("over_budget", f"this request reached its budget (${row['budget_usd']:.2f}); "
                                                 "raise the budget or confirm the override to continue", 402)

    def _tool_spec(self, row: dict) -> dict:
        opts = json.loads(row.get("options") or "{}")
        profile = PROFILES.get(row["profile"], {})
        tools = list(profile.get("tools") or opts.get("tools") or [])
        if not tools:
            return {}
        a = opts.get("analysis") or {}
        return {"tools": tools, "tool_options": {"rea": {"web": bool(a.get("web"))}}, "analysis": a}

    async def _start(self, tid: int, prompt: str, mode: str, attachments: list[str], visual: bool) -> dict:
        row = self._row(tid)
        spec = self._tool_spec(row)
        # Resolve older inputs only through this ticket's run records. Keep originals attached to their
        # first task for history. A transfer references those immutable uploads without copying their bytes.
        options = json.loads(row.get("options") or "{}")
        original = options.get("input_ids") or []
        inherited = []
        for old in dict.fromkeys(r["task_id"] for r in self._runs(tid)):
            inherited.extend(r["id"] for r in self.agent._attachment_rows(old))
        inherited = list(dict.fromkeys(inherited))
        attachments = [aid for aid in dict.fromkeys(original + attachments) if aid not in inherited]
        revisions = [json.loads(e["data"])["text"] for e in self.db.all(
            "SELECT data FROM ticket_events WHERE ticket_id=? AND kind='revision' ORDER BY id", (tid,))]
        critic = CriticConfig(**options["visual_critic"]) if options.get("visual_critic") else None
        task = await self.agent.create(prompt, row["model"], row["repo"], row["base"], visual,
                                       bool(critic and critic.enabled), attachments,
                                       spec.get("tools"), spec.get("tool_options"), spec.get("analysis"),
                                       pin_model=bool(options.get("pin_model")), inherited=inherited, prior_requirements=revisions, critic_config=critic,
                                       owner_brief=row["description"] + "\n\n" + self._prompt_tail(
                                           row, PROFILES.get(row["profile"], PROFILES["development"]), ""))
        self.db.x("INSERT INTO ticket_runs(ticket_id,task_id,revision,mode,created) VALUES(?,?,?,?,?)",
                  (tid, task["id"], row["revision"], mode, time.time()))
        self.agent.set_quality_budget(task["id"], float(row["budget_usd"] or 0))
        self._event(tid, "execution", "system", task_id=task["id"], mode=mode, model=row["model"])
        return task

    async def create(self, body: dict) -> dict:
        description = str(body.get("description") or "").strip()
        if not 5 <= len(description) <= 20000:
            raise TicketError("invalid", "describe the request (5–20000 characters)")
        rtype = body.get("type") or "development"
        if rtype not in TYPES:
            raise TicketError("invalid", "unknown request type")
        profile = body.get("profile") or TYPE_PROFILE.get(rtype, "development")
        if profile not in PROFILES:
            raise TicketError("invalid", "unknown agent profile")
        priority = body.get("priority") or "normal"
        if priority not in PRIORITIES:
            raise TicketError("invalid", "priority must be low, normal, high or urgent")
        model = body.get("model") or PROFILES[profile]["model"]
        budget = float(body.get("budget_usd") or 0)
        if not 0 <= budget <= 1000:
            raise TicketError("invalid", "budget must be 0–1000 USD")
        repo = str(body.get("repo") or "").strip()
        title = str(body.get("title") or "").strip()[:120] or _title_from(description)
        options: dict[str, Any] = {"pin_model": True} if body.get("model") else {}
        if body.get("visual_critic"):
            config = CriticConfig(**body["visual_critic"])
            if config.enabled:
                info = self.agent.router.info(config.target)
                ok, _, reason = self.agent.router.usable(config.target, fallback=False, capability="vision")
                if (config.target not in config.allowed_targets or not info or info.get("kind") != "api"
                        or not self.agent.router.supports(config.target, "vision") or not ok
                        or self.agent.router.price(config.target) is None):
                    raise TicketError("invalid", reason or "Choose an available visual reviewer with known pricing")
            options["visual_critic"] = config.model_dump()
        if body.get("attachments"):
            try:
                options["input_ids"] = [r["id"] for r in self.agent.attachments.select(body["attachments"])]
            except ValueError as e:
                raise TicketError("attachment", str(e)) from e
        studio = body.get("studio")
        if isinstance(studio, dict) and isinstance(studio.get("project_id"), int):
            options["studio"] = {"project_id": studio["project_id"]}     # NOVA Game Studio request (protection applies)
        composed = profile in REA_COMPOSABLE and bool(str(body.get("analysis_target") or "").strip())
        if composed:
            options["tools"] = ["rea"]
        if PROFILES[profile].get("tools") or composed:
            target = str(body.get("analysis_target") or "").strip()
            if not 1 <= len(target) <= 600:
                raise TicketError("invalid", "name the target to analyse (URL, uploaded file or path)")
            if body.get("analysis_authorized") is not True:
                raise TicketError("not_authorized", "confirm that you are authorized to analyse this target")
            options["analysis"] = {"target": target, "authorized": True, "web": bool(body.get("analysis_web")),
                                   "scope": "static analysis" + (" and isolated-browser analysis" if body.get("analysis_web") else ""),
                                   "expected": str(body.get("expected_output") or "")[:1000]}
            st = self.agent.ctrl.settings.get()
            if not st.get("agent_tools_rea", True):
                raise TicketError("tool_disabled", "application analysis (REA) is turned off in Tools", 403)
            if options["analysis"]["web"] and not st.get("agent_tools_rea_web", False):
                raise TicketError("tool_disabled", "dynamic web analysis is turned off in Tools", 403)
        now = time.time()
        cur = self.db.x("INSERT INTO tickets(title,description,type,profile,project,repo,base,model,priority,acceptance,"
                        "budget_usd,status,revision,created,updated,options) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (title, description, rtype, profile, str(body.get("project") or repo), repo,
                         str(body.get("base") or "").strip(), model, priority,
                         str(body.get("acceptance") or "").strip()[:4000], budget, "new", 1, now, now,
                         json.dumps(options)))
        tid = cur.lastrowid
        self._event(tid, "created", "owner", title=title, type=rtype, profile=profile, repo=repo,
                    attachments=len(body.get("attachments") or []))
        warning = ""
        if body.get("start", True):
            try:
                await self._start(tid, self._prompt(self._row(tid)), "new", list(body.get("attachments") or []),
                                  bool(body.get("visual_inspection")))
                self._move(tid, "in_progress", "system", "the agent started")
            except AgentError as e:
                if e.code in ("not_authorized", "tool_disabled"):
                    raise TicketError(e.code, e.message, e.status)
                warning = e.message
                self._event(tid, "execution_failed", "system", message=e.message)
                self._move(tid, "waiting_input", "system", f"the agent could not start: {e.message}")
        out = self.detail(tid)
        if warning:
            out["warning"] = warning
        return out

    async def revise(self, tid: int, feedback: str, attachments: list[str], model: str = "", override: bool = False,
                     question: bool = False, retry: bool = False) -> dict:
        row = self.reconcile(tid)
        feedback = (feedback or "").strip()
        if not 1 <= len(feedback) <= 20000:
            raise TicketError("invalid", "write the feedback (up to 20000 characters)")
        if row["status"] in ("in_progress", "queued"):
            raise TicketError("busy", "the agent is still working on this request; wait or stop it first", 409)
        if row["status"] in ("closed", "cancelled"):
            raise TicketError("invalid_transition", "reopen the request first", 409)
        if (question or retry) and row["status"] not in ("ready_for_review", "waiting_input"):
            raise TicketError("invalid_transition", "questions and retries need a request that is waiting for you", 409)
        self._check_budget(row, override)
        if model:
            options = {**json.loads(row.get("options") or "{}"), "pin_model": True}
            self.db.x("UPDATE tickets SET model=?,options=? WHERE id=?", (model, json.dumps(options), tid))
        if retry:
            text = feedback
        elif question:
            text = ("Question from the owner — answer it in your report; do not change files unless the question asks "
                    f"for it:\n\n{feedback}")
        else:
            self.db.x("UPDATE tickets SET revision=revision+1 WHERE id=?", (tid,))
            text = f"Revision requested by the owner. Keep everything that already works and apply this feedback:\n\n{feedback}"
            self._move(tid, "revision_requested", "owner", "revision requested")
        row = self._row(tid)
        self._event(tid, "retry" if retry else "question" if question else "revision", "owner", text=feedback,
                    revision=row["revision"], attachments=len(attachments))
        if not question and not retry:
            self.agent.knowledge.record_feedback(row, feedback)
        task = self._latest_task(tid)
        try:
            lost = ""
            if task and task.get("started") and task["state"] in FINAL:
                # Same agent session and workspace: the agent keeps its full context.
                try:
                    pinned = json.loads(row.get("options") or "{}").get("pin_model")
                    selected_model = row["model"] if pinned else model or None
                    await self.agent.message(task["id"], text, selected_model, False, False, attachments,
                                             requirement="" if (question or retry) else feedback)
                    self.db.x("INSERT INTO ticket_runs(ticket_id,task_id,revision,mode,created) VALUES(?,?,?,?,?)",
                              (tid, task["id"], row["revision"], "continued", time.time()))
                    self._event(tid, "execution", "system", task_id=task["id"], mode="continued", model=model or row["model"])
                except AgentError as e:
                    if e.code != "expired":
                        raise
                    # Owner report 2026-12-03: the agent workspace no longer had the execution, and Retry repeated
                    # the same error forever. Continue in a NEW execution instead, saying plainly what was lost.
                    lost = e.message
                    self._event(tid, "workspace_lost", "system", task_id=task["id"], message=e.message)
            if lost or not (task and task.get("started") and task["state"] in FINAL):
                # No resumable session: a new execution receives the objective, the previous outcome and the feedback.
                prior = ""
                if task:
                    report = task.get("report") or {}
                    prior = (f"Previous attempt (execution {task['id']}): state {task['state']}"
                             f"{', outcome ' + str(task.get('outcome')) if task.get('outcome') else ''}. "
                             f"{str(report.get('why') or task.get('error') or '')[:1500]}")
                if lost:
                    prior += ("\nThe previous agent workspace no longer exists, so files it changed but did not publish "
                              "are gone. Start from the repository as it is now; do not assume earlier files exist.")
                    if retry:
                        text = "Do the request again from the start in this new workspace and finish it."
                await self._start(tid, self._prompt(row, f"{prior}\n\n{text}".strip()), "transferred", attachments, False)
            self._move(tid, "in_progress", "system", "retry started" if retry else "the agent is answering" if question
                       else "the agent started the revision")
        except AgentError as e:
            self._event(tid, "execution_failed", "system", message=e.message)
            try:
                self._move(tid, "waiting_input", "system", f"the agent could not start: {e.message}")
            except TicketError:
                pass
            raise TicketError(e.code, e.message, e.status)
        return self.detail(tid)

    async def retry(self, tid: int, override: bool = False) -> dict:
        row = self.reconcile(tid)
        if row["status"] != "waiting_input":
            raise TicketError("invalid_transition", "only a request waiting for input can be retried", 409)
        task = self._latest_task(tid)
        if task and task.get("started") and task["state"] in ("failed", "timeout", "cancelled"):
            return await self.revise(tid, "The previous run was interrupted. Check the workspace state, continue the "
                                          "work where it stopped, and finish.", [], override=override, retry=True)
        self._check_budget(row, override)
        try:
            await self._start(tid, self._prompt(row), "retry", [], False)
            self._move(tid, "in_progress", "system", "retry started")
        except AgentError as e:
            self._event(tid, "execution_failed", "system", message=e.message)
            raise TicketError(e.code, e.message, e.status)
        return self.detail(tid)

    def accept(self, tid: int, note: str = "") -> dict:
        self.reconcile(tid)
        self._move(tid, "resolved", "owner", "resolution accepted")
        self.db.x("UPDATE tickets SET resolution=? WHERE id=?", ((note or "Accepted by the owner").strip()[:4000], tid))
        self._event(tid, "accepted", "owner", note=note)
        return self.detail(tid)

    def close(self, tid: int, note: str = "") -> dict:
        self.reconcile(tid)
        self._move(tid, "closed", "owner", note or "closed")
        return self.detail(tid)

    def reopen(self, tid: int, note: str = "") -> dict:
        self._move(tid, "waiting_input", "owner", note or "reopened")
        return self.detail(tid)

    async def cancel(self, tid: int, note: str = "") -> dict:
        row = self.reconcile(tid)
        task = self._latest_task(tid)
        if task and (task["state"] in RUNNING or self.agent.orchestration_active(task["id"])):
            try:
                await self.agent.cancel(task["id"])
            except AgentError:
                pass
        if row["status"] not in DECIDED:
            self._move(tid, "cancelled", "owner", note or "cancelled")
        return self.detail(tid)

    def comment(self, tid: int, text: str) -> dict:
        self._row(tid)
        text = (text or "").strip()
        if not 1 <= len(text) <= 8000:
            raise TicketError("invalid", "write a comment (up to 8000 characters)")
        self._event(tid, "comment", "owner", text=text)
        return self.detail(tid)

    def update(self, tid: int, ch: dict) -> dict:
        row = self._row(tid)
        sets, args = [], []
        for key in ("title", "acceptance", "priority", "budget_usd", "model"):
            if key in ch and ch[key] is not None:
                value = ch[key]
                if key == "priority" and value not in PRIORITIES:
                    raise TicketError("invalid", "unknown priority")
                if key == "budget_usd":
                    value = float(value)
                    if not 0 <= value <= 1000:
                        raise TicketError("invalid", "budget must be 0–1000 USD")
                sets.append(f"{key}=?")
                args.append(str(value)[:4000] if isinstance(value, str) else value)
        if ch.get("model"):
            sets.append("options=?")
            args.append(json.dumps({**json.loads(row.get("options") or "{}"), "pin_model": True}))
        if sets:
            self.db.x(f"UPDATE tickets SET {', '.join(sets)}, updated=? WHERE id=?", (*args, time.time(), row["id"]))
            self._event(tid, "updated", "owner", fields=sorted(k for k in ch if ch[k] is not None))
        return self.detail(tid)


class TicketBody(BaseModel):
    description: str
    title: str = ""
    type: str = "development"
    profile: str = ""
    project: str = ""
    repo: str = ""
    base: str = ""
    model: str = ""
    priority: str = "normal"
    acceptance: str = ""
    budget_usd: float = 0
    attachments: list[str] = Field(default_factory=list)
    visual_inspection: bool = False
    visual_critic: Optional[CriticConfig] = None
    start: bool = True
    analysis_target: str = ""
    analysis_authorized: bool = False
    analysis_web: bool = False
    expected_output: str = ""


class ReviseBody(BaseModel):
    text: str
    attachments: list[str] = Field(default_factory=list)
    model: str = ""
    override_budget: bool = False
    question: bool = False


class NoteBody(BaseModel):
    text: str = ""


class UpdateBody(BaseModel):
    title: Optional[str] = None
    acceptance: Optional[str] = None
    priority: Optional[str] = None
    budget_usd: Optional[float] = None
    model: Optional[str] = None


def register(app: FastAPI, agent: AgentManager, admin, admin_write) -> Tickets:
    svc = Tickets(agent)
    try:
        svc.backfill()
    except Exception:  # noqa: BLE001 — never block startup on the additive migration
        pass

    def err(e: Exception) -> JSONResponse:
        return JSONResponse(status_code=getattr(e, "status", 400),
                            content={"error": getattr(e, "code", "invalid"), "message": getattr(e, "message", str(e))})

    @app.get("/autopilot/api/tickets", dependencies=[Depends(admin)])
    async def list_tickets():
        return {"tickets": svc.list(), "types": TYPES,
                "profiles": {k: {"label": v["label"], "model": v["model"]} for k, v in PROFILES.items()},
                "type_profile": TYPE_PROFILE, "statuses": STATUSES}

    @app.post("/autopilot/api/tickets", dependencies=[Depends(admin_write)])
    async def create_ticket(body: TicketBody):
        try:
            return await svc.create(body.model_dump())
        except (TicketError, AgentError) as e:
            return err(e)

    @app.get("/autopilot/api/tickets/{tid}", dependencies=[Depends(admin)])
    async def ticket(tid: int):
        try:
            return svc.detail(tid)
        except TicketError as e:
            return err(e)

    @app.patch("/autopilot/api/tickets/{tid}", dependencies=[Depends(admin_write)])
    async def update_ticket(tid: int, body: UpdateBody):
        try:
            return svc.update(tid, body.model_dump())
        except TicketError as e:
            return err(e)

    @app.post("/autopilot/api/tickets/{tid}/revise", dependencies=[Depends(admin_write)])
    async def revise(tid: int, body: ReviseBody):
        try:
            return await svc.revise(tid, body.text, body.attachments, body.model, body.override_budget, body.question)
        except (TicketError, AgentError) as e:
            return err(e)

    @app.post("/autopilot/api/tickets/{tid}/retry", dependencies=[Depends(admin_write)])
    async def retry(tid: int):
        try:
            return await svc.retry(tid)
        except (TicketError, AgentError) as e:
            return err(e)

    for action in ("accept", "close", "reopen"):
        def make(name: str):
            async def handler(tid: int, body: NoteBody):
                try:
                    return getattr(svc, name)(tid, body.text)
                except TicketError as e:
                    return err(e)
            return handler
        app.post(f"/autopilot/api/tickets/{{tid}}/{action}", dependencies=[Depends(admin_write)])(make(action))

    @app.post("/autopilot/api/tickets/{tid}/cancel", dependencies=[Depends(admin_write)])
    async def cancel(tid: int, body: NoteBody):
        try:
            return await svc.cancel(tid, body.text)
        except TicketError as e:
            return err(e)

    @app.post("/autopilot/api/tickets/{tid}/comments", dependencies=[Depends(admin_write)])
    async def comment(tid: int, body: NoteBody):
        try:
            return svc.comment(tid, body.text)
        except TicketError as e:
            return err(e)

    return svc
