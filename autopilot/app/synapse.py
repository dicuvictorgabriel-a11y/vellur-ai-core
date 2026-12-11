"""Experimental n8n control plane. Execution, credentials, budgets and evidence stay in NOVA.

Enabled only by the separate synapse_main entry point. Production does not import this module.
No arbitrary command, provider key, host path or general admin API is exposed to n8n.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import copy
import hashlib
import hmac
import json
import time

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .agent import AgentError, AgentManager, CONTINUE_PROMPT, FINAL
from . import quality as qa, workflow as wfi
from .router import Router
from .synapse_contract import (VERSION, OWNED, MAX_CONTINUATIONS, MAX_CORRECTIONS, ContractError, ConfigurationError, canonical,
                               describe, error_body, integer, request_body, validate)

CURRENT = contextvars.ContextVar("synapse_configuration", default=None)


class ControlPlane:
    owned_settings = OWNED

    def __init__(self, db, url: str, secret: str, transport=None):
        if len(secret) < 32:
            raise ValueError("SYNAPSE service key must have at least 32 characters")
        self.db, self.url, self.secret = db, url.rstrip("/"), secret
        self.http = httpx.AsyncClient(transport=transport, timeout=20,
                                     headers={"X-Synapse-Token": secret})
        self.latest = None
        self.refresh_lock = asyncio.Lock()
        self.agent = None

    async def refresh(self, force=False):
        async with self.refresh_lock:
            if not force and self.latest and time.time() - self.latest["captured_at"] < 5:
                return copy.deepcopy(self.latest)
            response = await self.http.get(self.url + "/synapse/config")
            response.raise_for_status()
            try:
                candidate = validate(response.json())
            except ConfigurationError as error:
                failure = ContractError("invalid_configuration", "Published n8n configuration failed validation.", 503)
                failure.details = error.details
                raise failure from None
            except ValueError:
                raise ContractError("invalid_configuration", "n8n configuration must return valid JSON.", 503) from None
            self.latest = candidate
            return copy.deepcopy(self.latest)

    def settings_overlay(self):
        snap = CURRENT.get() or self.latest
        return copy.deepcopy(snap["config"]["settings"]) if snap else {}

    @contextlib.contextmanager
    def bind(self, snapshot):
        token = CURRENT.set(snapshot)
        try:
            yield
        finally:
            CURRENT.reset(token)

    def state(self, tid):
        return self.db.kv_get(f"synapse_task_{int(tid)}") or {}

    def save(self, tid, value):
        self.db.kv_set(f"synapse_task_{int(tid)}", value)

    def snapshot(self, tid):
        return self.state(tid).get("snapshot") or CURRENT.get() or self.latest

    def public(self):
        return {"contract_version": VERSION, "experimental": True, "owner": "n8n", "read_only_settings": sorted(OWNED),
                "config_digest": (self.latest or {}).get("digest", ""),
                "configuration_url": "https://n8n.vellurdigital.com/workflow/SynapseConfiguration01",
                "orchestration_url": "https://n8n.vellurdigital.com/workflow/SynapseOrchestration01"}

    async def close(self):
        await self.http.aclose()

    def run_token(self):
        # Standard short-lived HS256 JWT; the long-lived service secret never enters webhook execution data.
        def part(data):
            return base64.urlsafe_b64encode(canonical(data).encode()).rstrip(b"=")
        payload = part({"iat": int(time.time()), "exp": int(time.time()) + 60, "iss": "nova-synapse"})
        message = part({"alg": "HS256", "typ": "JWT"}) + b"." + payload
        signature = base64.urlsafe_b64encode(hmac.new(self.secret.encode(), message, hashlib.sha256).digest()).rstrip(b"=")
        return (message + b"." + signature).decode()


class SynapseRouter(Router):
    """Use the task's pinned n8n routing plan, including during streamed inference."""
    def __init__(self, ctrl, plane, transport=None):
        super().__init__(ctrl, transport)
        self.plane = plane

    def _snapshot(self, tag):
        prefix, _, suffix = tag.partition(":")
        return self.plane.snapshot(int(suffix)) if prefix in ("task", "critic") and suffix.isdigit() else CURRENT.get()

    def request_budget(self, tag):
        suffix = tag.partition(":")[2]
        quality = self.db.kv_get(f"task_quality_{suffix}") or {} if suffix.isdigit() else {}
        return float(quality.get("budget_usd") or 0)

    async def handle(self, *args, **kwargs):
        tag = kwargs.get("tag", args[5] if len(args) > 5 else "")
        snapshot = self._snapshot(tag)
        with self.plane.bind(snapshot):
            response = await super().handle(*args, **kwargs)
        if response.stream:
            original = response.stream
            async def stream():
                with self.plane.bind(snapshot):
                    async for chunk in original:
                        yield chunk
            response.stream = stream()
        return response

    async def _send(self, target, role, path, query, headers, payload, tag, rid=0, did=0):
        with self.plane.bind(self._snapshot(tag)):
            return await super()._send(target, role, path, query, headers, payload, tag, rid, did)


class SynapseAgent(AgentManager):
    """n8n chooses orchestration; this class exposes bounded native NOVA execution actions."""
    def __init__(self, ctrl, router, plane, **kwargs):
        super().__init__(ctrl, router, **kwargs)
        self.plane = plane
        plane.agent = self
        self.steps = {}
        self.command_lock = asyncio.Lock()

    def _check_can_run(self):
        # A separate runner protects production task 86 and all later production work.
        ok, why = self.available()
        if not ok:
            raise AgentError("unavailable", why, 503)
        for row in self.db.all("SELECT id FROM tasks WHERE state NOT IN ('done','failed','cancelled','timeout','over_budget')"):
            if self.plane.state(row["id"]):
                raise AgentError("busy", "another SYNAPSE execution is running", 409)
        if self.ctrl.budget.status(self.ctrl.settings.get(), None, self.ctrl.clock())["exhausted"]:
            raise AgentError("budget", "NOVA budget exhausted", 402)

    def classify_task(self, prompt, criteria, design):
        snap = CURRENT.get()
        return wfi.classify(prompt, criteria, design, spec=snap["config"]["classification"] if snap else None)

    def prompt_template(self, tid, kind="agent"):
        snap = self.plane.snapshot(tid) if tid else CURRENT.get()
        if snap:
            return snap["config"]["visual_prompt" if kind == "visual" else "system_prompt"]
        return super().prompt_template(tid, kind)

    def knowledge_for_task(self, prompt, repo, task_id):
        snap = self.plane.snapshot(task_id) if task_id else CURRENT.get()
        policy = snap["config"]["memory"] if snap else {"enabled": True, "records": 6, "characters": 6000}
        return self.knowledge.for_task(prompt, repo, limit=int(policy["records"]), budget=int(policy["characters"])) if policy["enabled"] else ("", [])

    def _allowed_tools(self, spec):
        snap = CURRENT.get() or self.plane.latest
        allowed = snap["config"]["allowed_tools"] if snap else []
        return [tool for tool in super()._allowed_tools(spec) if tool in allowed]

    async def create(self, *args, **kwargs):
        snapshot = await self.plane.refresh(force=True)
        with self.plane.bind(snapshot):
            task = await super().create(*args, **kwargs)
        self._record_snapshot(task, snapshot)
        return task

    async def message(self, tid, *args, **kwargs):
        self._require_owned(tid)
        snapshot = await self.plane.refresh(force=True)
        with self.plane.bind(snapshot):
            task = await super().message(tid, *args, **kwargs)
        self._record_snapshot(task, snapshot)
        return task

    def _record_snapshot(self, task, snapshot):
        tid, run = task["id"], int(task["runs"] or 1)
        self.db.kv_set(f"synapse_snapshot_{tid}_{run}", snapshot)
        # A follow-up is a new orchestration generation, even when it reuses the same runner session.
        # QA is a projection of this immutable policy, never a second configuration authority.
        q = self.quality(tid)
        if q:
            q.update(limit=snapshot["config"]["settings"]["agent_quality_corrections"], attempts=0)
            self._save_quality(tid, q)
        self.plane.save(tid, {"contract_version": VERSION, "snapshot": snapshot, "initial_run": run,
                              "continuations": 0, "corrections": 0, "terminal": False,
                              "cancel_requested": False, "step": None, "workflow_execution": ""})
        self._ev(tid, run, "notice", text=f"SYNAPSE: n8n configuration {snapshot['config']['release']} ({snapshot['digest'][:12]}) pinned for this execution.",
                 config_digest=snapshot["digest"], source=snapshot["source"])

    def _require_owned(self, tid):
        if not self.plane.state(tid):
            raise AgentError("scope", "This action is restricted to SYNAPSE experimental tasks", 403)

    def _execution(self, tid):
        self._require_owned(tid)
        state, task = self.plane.state(tid), self.task(tid)
        if not task:
            raise ContractError("invalid_state", "SYNAPSE execution has no NOVA task.", 409)
        try:
            config = state["snapshot"]["config"]
            limits = {"max_continuations": config["max_continuations"],
                      "max_corrections": config["settings"]["agent_quality_corrections"]}
            if not integer(limits["max_continuations"], 0, MAX_CONTINUATIONS) or not integer(limits["max_corrections"], 0, MAX_CORRECTIONS):
                raise ValueError
            if not integer(task["runs"], 1, 2**31 - 1) or not integer(state["initial_run"], 1, task["runs"]):
                raise ValueError
            if not isinstance(state["snapshot"]["digest"], str) or len(state["snapshot"]["digest"]) != 64:
                raise ValueError
            for key, maximum in (("continuations", MAX_CONTINUATIONS), ("corrections", MAX_CORRECTIONS)):
                if not integer(state.get(key, 0), 0, maximum):
                    raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ContractError("invalid_state", "Stored SYNAPSE snapshot or counters are invalid; inspect the pilot task.", 409) from None
        return state, task, limits

    def _check_reference(self, tid, reference, *, lease=True, check_run=False):
        state, task, _ = self._execution(tid)
        if reference.get("config_digest") is not None and not hmac.compare_digest(state["snapshot"]["digest"], reference["config_digest"]):
            raise ContractError("snapshot", "Configuration snapshot mismatch.", 409, field="config_digest")
        if reference.get("initial_run") is not None and reference["initial_run"] != state["initial_run"]:
            raise ContractError("stale_generation", "This request belongs to an older orchestration generation.", 409, field="initial_run")
        if lease and reference.get("execution_id") is not None and state.get("workflow_execution") != reference["execution_id"]:
            raise ContractError("scope", "n8n execution lease mismatch.", 403, field="execution_id")
        if check_run and reference.get("run") is not None and reference["run"] != task["runs"]:
            raise ContractError("stale_run", "This command references an older execution phase.", 409, field="run")
        return state, task

    async def _drive(self, tid, prompt, first, visual_inspection=False, auto_screenshots=False):
        # super.create schedules this coroutine; _record_snapshot runs before control returns to the loop.
        await asyncio.sleep(0)
        state = self.plane.state(tid)
        state.update(prompt=prompt, first=first, visual_inspection=visual_inspection, auto_screenshots=auto_screenshots)
        self.plane.save(tid, state)
        try:
            request = self.plane.http.build_request("POST", self.plane.url + "/synapse/run", json={
                "contract_version": VERSION, "task_id": tid, "run": state["initial_run"],
                "initial_run": state["initial_run"], "config_digest": state["snapshot"]["digest"]})
            request.headers.pop("x-synapse-token", None)
            request.headers["Authorization"] = "Bearer " + self.plane.run_token()
            response = await self.plane.http.send(request)
            response.raise_for_status()
            deadline = time.time() + 60 * float(self.ctrl.settings.get()["agent_max_minutes"]) * 7 + 300
            while not self.plane.state(tid).get("terminal"):
                if time.time() > deadline:
                    raise AgentError("orchestration_timeout", "n8n orchestration stopped responding")
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # An ambiguous dispatch/timeout must not leave the isolated executor working without orchestration.
            with contextlib.suppress(Exception):
                await self._runner("POST", f"/tasks/{tid}/cancel", timeout=5)
            job = self.steps.get(tid)
            if job:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
            self._set(tid, state="failed", outcome="failed", error=f"SYNAPSE orchestration: {type(error).__name__}", ended=time.time())
            state = self.plane.state(tid)
            if state.get("step"):
                state["step"]["status"] = "failed"
            state.update(terminal=True, last_error={"code": "orchestration_failed", "message": "n8n orchestration could not complete."})
            self.plane.save(tid, state)
            self._ev(tid, int(self.task(tid)["runs"]), "error", message="SYNAPSE orchestration could not complete; inspect the n8n execution.")
        finally:
            self._jobs.pop(tid, None)

    def status(self, tid, **reference):
        state, task = self._check_reference(tid, reference)
        config = state["snapshot"]["config"]
        limits = {"max_continuations": config["max_continuations"], "max_corrections": config["settings"]["agent_quality_corrections"]}
        step = state.get("step") or {}
        cancelled = bool(state.get("cancel_requested") or task["state"] in ("cancelling", "cancelled"))
        terminal = bool(state.get("terminal"))
        done = step.get("status") in ("done", "failed") or (not step and (cancelled or terminal or task["state"] in FINAL))
        active = done and not terminal and not cancelled
        report = task.get("report") if isinstance(task.get("report"), dict) else {}
        needs = bool(active and task["state"] == "done" and report.get("stop_reason") == "length" and report.get("outcome") == "incomplete")
        q = self.quality(tid)
        last = q.get("last") if isinstance(q.get("last"), dict) else {}
        # Preserve native budget/fingerprint guards, with the snapshot as the sole policy authority.
        effective = dict(q, attempts=state.get("corrections", 0), limit=limits["max_corrections"])
        with self.plane.bind(state["snapshot"]):
            blocked = self._correction_blocker(tid, effective) if active and last.get("correctable") else ""
        can_correct = bool(active and task["state"] == "done" and q.get("enabled") and
                           last.get("run") == task["runs"] and last.get("correctable") and not blocked)
        generation, run = state["initial_run"], task["runs"]
        return {"contract_version": VERSION, "task_id": tid, "run": run, "initial_run": generation,
                "config_digest": state["snapshot"]["digest"], "execution_id": state.get("workflow_execution") or "",
                "phase": step.get("mode") or "none", "phase_state": step.get("status") or "idle", "phase_done": bool(done),
                "terminal": terminal, "state": task.get("state") or "queued", "outcome": task.get("outcome") or "",
                "cancelled": cancelled, "needs_continuation": needs,
                "can_continue": bool(needs and state.get("continuations", 0) < limits["max_continuations"]),
                "continuations": state.get("continuations", 0), "max_continuations": limits["max_continuations"],
                "can_correct": can_correct, "corrections": state.get("corrections", 0), "max_corrections": limits["max_corrections"],
                "correction_blocker": blocked or "", "quality": last.get("delivery") or "unverified",
                "classification": self.workflow(tid).get("class") or "", "visual": bool(self.workflow(tid).get("visual")),
                "idempotency_keys": {mode: f"{generation}:{mode}:{run}" for mode in ("initial", "continue", "correct")},
                "idempotent_replay": False, "last_error": state.get("last_error") or {"code": "", "message": ""}}

    async def prepare(self, tid, digest, execution_id, **reference):
        request_body("prepare", {"task_id": tid, "config_digest": digest, "execution_id": execution_id, **reference})
        async with self.command_lock:
            state, task = self._check_reference(tid, {**reference, "config_digest": digest}, lease=False)
            if reference.get("run") is not None and reference["run"] != state["initial_run"]:
                raise ContractError("stale_generation", "prepare.run must reference the admitted initial run.", 409, field="run")
            if state.get("workflow_execution") and state["workflow_execution"] != execution_id:
                raise AgentError("duplicate", "another n8n execution already owns this request", 409)
            state["workflow_execution"] = execution_id
            self.plane.save(tid, state)
            return self.status(tid)

    async def execute_phase(self, tid, mode, execution_id, idempotency_key, **reference):
        request_body("execute", {"task_id": tid, "mode": mode, "execution_id": execution_id, "idempotency_key": idempotency_key, **reference})
        async with self.command_lock:
            state, task = self._check_reference(tid, {**reference, "execution_id": execution_id})
            # Namespace by admission generation: follow-ups may reuse the same NOVA task ID.
            store_key = f"synapse_step_{tid}_{state['initial_run']}_" + hashlib.sha256(idempotency_key.encode()).hexdigest()
            saved = self.db.kv_get(store_key)
            if not saved:
                legacy = self.db.kv_get(f"synapse_step_{tid}_{idempotency_key}")
                if legacy and legacy.get("run", 0) >= state["initial_run"]:
                    saved = legacy
            if saved:
                if saved["mode"] != mode or (reference.get("run") is not None and saved.get("input_run", saved["run"] - (mode != "initial")) != reference["run"]):
                    raise ContractError("idempotency_conflict", "This key was already used for a different command.", 409, field="idempotency_key")
                return {**self.status(tid), "idempotent_replay": True}
            self._check_reference(tid, reference, check_run=True)
            if state.get("terminal") or state.get("cancel_requested") or task["state"] in ("cancelling", "cancelled"):
                raise AgentError("cancelled", "execution has been cancelled or finalized", 409)
            if task["state"] in ("failed", "timeout", "over_budget"):
                raise ContractError("invalid_transition", "Failed executions cannot start another phase.", 409)
            if (state.get("step") or {}).get("status") == "running":
                raise AgentError("busy", "previous phase is still running", 409)
            if mode == "initial" and state.get("step"):
                raise AgentError("duplicate", "initial phase already started", 409)
            if "prompt" not in state or "first" not in state:
                raise ContractError("not_ready", "NOVA dispatch preparation has not completed; retry shortly.", 409, retryable=True)
            input_run = task["runs"]
            prompt, first = state["prompt"], state["first"]
            quality_update = None
            if mode == "continue":
                status = self.status(tid)
                if not status["can_continue"]:
                    raise AgentError("limit", "continuation is not permitted", 409)
                state["continuations"] += 1
                prompt, first = CONTINUE_PROMPT, False
            if mode == "correct":
                with self.plane.bind(state["snapshot"]):
                    status = self.status(tid)
                    if not status["can_correct"]:
                        raise AgentError("limit", "NOVA verification/budget blocks correction", 409)
                    q = self.quality(tid)
                    q.update(attempts=state["corrections"] + 1, limit=status["max_corrections"])
                    prompt = qa.correction_prompt(q["last"], q["attempts"], int(q["limit"]), q["last"].get("shots", []), self._can_see(self.task(tid)["model"]))
                    quality_update = q
                state["corrections"] += 1
                first = False
            run = input_run + (mode != "initial")
            state["step"] = {"key": idempotency_key, "mode": mode, "status": "running", "run": run}
            # Reuse NOVA's SQLite transaction: the journal, counters, QA projection and native run
            # become durable together, before any asynchronous execution can start.
            with self.db.transaction() as connection:
                if mode != "initial":
                    connection.execute("UPDATE tasks SET state='queued',runs=?,outcome='',updated=? WHERE id=?", (run, time.time(), tid))
                values = [(store_key, {"mode": mode, "run": run, "input_run": input_run}), (f"synapse_task_{tid}", state)]
                if quality_update is not None:
                    values.append((f"task_quality_{tid}", quality_update))
                for key, value in values:
                    connection.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
            if mode != "initial":
                self._ev(tid, run, "user", text=prompt, by="n8n")
            self._ev(tid, run, "notice", text=f"n8n selected execution phase: {mode}", execution_id=execution_id)
            self.steps[tid] = asyncio.create_task(self._phase(tid, prompt, first))
            return self.status(tid)

    async def _phase(self, tid, prompt, first, recover=False):
        state = self.plane.state(tid)
        failed = False
        try:
            with self.plane.bind(state["snapshot"]):
                if recover:
                    run = self.db.kv_get(f"task_run_{tid}") or {}
                    await self._follow(tid, int(self.task(tid)["runs"]), f"task:{tid}", run.get("cost0", 0), run.get("started", time.time()))
                else:
                    await super()._one_run(tid, prompt, first, f"task:{tid}", state.get("visual_inspection", False), state.get("auto_screenshots", False))
        except asyncio.CancelledError:
            raise
        except Exception as error:
            failed = True
            self._set(tid, state="failed", outcome="failed", error=type(error).__name__, ended=time.time())
            state = self.plane.state(tid)
            state["last_error"] = {"code": "phase_failed", "message": "Native NOVA execution failed (" + type(error).__name__ + ")."}
            self.plane.save(tid, state)
        finally:
            if not self._closing:
                state = self.plane.state(tid)
                failed = failed or self.task(tid)["state"] in ("failed", "timeout", "over_budget")
                state["step"]["status"] = "failed" if failed else "done"
                if failed and not state.get("last_error"):
                    state["last_error"] = {"code": "phase_failed", "message": "Native NOVA execution did not complete successfully."}
                if state.get("cancel_requested") or self.task(tid)["state"] == "cancelling":
                    self._set(tid, state="cancelled", outcome="cancelled", ended=time.time())
                self.plane.save(tid, state)
            self.steps.pop(tid, None)

    async def finalize(self, tid, execution_id, **reference):
        async with self.command_lock:
            state, task = self._check_reference(tid, {**reference, "execution_id": execution_id}, check_run=True)
            if state.get("terminal"):
                return {**self.status(tid), "idempotent_replay": True}
            if (state.get("step") or {}).get("status") == "running":
                raise ContractError("busy", "Execution is still running.", 409, retryable=True)
            if not state.get("step") and not state.get("cancel_requested") and task["state"] not in FINAL:
                raise ContractError("not_started", "An unstarted execution cannot be finalized.", 409)
            with self.plane.bind(state["snapshot"]):
                if state.get("cancel_requested") or task["state"] == "cancelling":
                    self._set(tid, state="cancelled", outcome="cancelled", ended=time.time())
                elif task["state"] == "publishing":
                    await self._auto_publish(tid)  # retains NOVA's publication guards
            state["terminal"] = True
            self.plane.save(tid, state)
            self._ev(tid, int(self.task(tid)["runs"]), "notice", text="n8n orchestration finalized; NOVA retains delivery and owner acceptance.",
                     config_digest=state["snapshot"]["digest"], execution_id=execution_id)
            return self.status(tid)

    def orchestration_active(self, tid):
        state = self.plane.state(tid)
        return bool(state and not state.get("terminal"))

    async def cancel(self, tid):
        async with self.command_lock:
            state, task, _ = self._execution(tid)
            if state.get("terminal") or state.get("cancel_requested"):
                return task
            state["cancel_requested"] = True
            self.plane.save(tid, state)
            if (state.get("step") or {}).get("status") == "running":
                self._set(tid, state="cancelling")
            else:
                # Cancellation in the gap between phases must veto the next correction/continuation.
                self._set(tid, state="cancelled", outcome="cancelled", ended=time.time())
        with contextlib.suppress(Exception):
            await self._runner("POST", f"/tasks/{tid}/cancel", timeout=5)
        return self.task(tid)

    async def recover_synapse(self):
        for row in self.db.all("SELECT id,state FROM tasks"):
            tid, state = row["id"], self.plane.state(row["id"])
            if not state or state.get("terminal"):
                continue
            if (state.get("step") or {}).get("status") == "running":
                if row["state"] in FINAL:
                    state["step"]["status"] = "failed" if row["state"] in ("failed", "timeout", "over_budget") else "done"
                    self.plane.save(tid, state)
                elif tid not in self.steps:
                    self.steps[tid] = asyncio.create_task(self._phase(tid, "", False, recover=True))
            # n8n's persisted polling execution resumes the orchestration; never redispatch an initial phase.

    async def close(self):
        self._closing = True
        for job in self.steps.values():
            job.cancel()
        await asyncio.gather(*list(self.steps.values()), return_exceptions=True)
        await super().close()


def register(app, plane: ControlPlane):
    admission_lock = asyncio.Lock()
    async def authenticate(request: Request):
        got = request.headers.get("x-synapse-token", "")
        if not hmac.compare_digest(got.encode(), plane.secret.encode()):
            raise HTTPException(401, detail="SYNAPSE authentication required")

    @app.get("/synapse/internal/contract", dependencies=[Depends(authenticate)])
    async def contract():
        return describe()

    @app.post("/synapse/internal/{action}", dependencies=[Depends(authenticate)])
    async def action(action: str, request: Request):
        try:
            try:
                raw = await request.json()
            except ValueError:
                raise ContractError("invalid_request", "Body must contain valid JSON.", field="body") from None
            body = request_body(action, raw)
            if action == "validate":
                snapshot = validate(body["config"])
                return {"contract_version": VERSION, "valid": True, "config_schema": 1,
                        "config_digest": snapshot["digest"], "max_continuations": snapshot["config"]["max_continuations"],
                        "max_corrections": snapshot["config"]["settings"]["agent_quality_corrections"]}
            tid = body.pop("task_id")
            body.pop("contract_version")
            if action == "prepare":
                digest, eid = body.pop("config_digest"), body.pop("execution_id")
                return await plane.agent.prepare(tid, digest, eid, **body)
            if action == "execute":
                mode, eid, key = body.pop("mode"), body.pop("execution_id"), body.pop("idempotency_key")
                return await plane.agent.execute_phase(tid, mode, eid, key, **body)
            if action == "status":
                return plane.agent.status(tid, **body)
            if action == "finalize":
                eid = body.pop("execution_id")
                return await plane.agent.finalize(tid, eid, **body)
        except ConfigurationError as error:
            return JSONResponse({"contract_version": VERSION, "error": "invalid_configuration",
                                 "message": "Configuration failed validation.", "details": error.details, "retryable": False}, status_code=400)
        except AgentError as error:
            return JSONResponse(error_body(error), status_code=error.status)
        except Exception:
            # Server-state defects are not malformed requests. Never put exception values/secrets on the wire.
            error = ContractError("internal_error", "SYNAPSE backend error; inspect the experimental task.", 500)
            return JSONResponse(error_body(error), status_code=500)

    @app.get("/autopilot/api/synapse")
    async def configuration(request: Request):
        # This public metadata reveals no account data, provider credentials or service key.
        return plane.public()

    @app.middleware("http")
    async def controls(request, call_next):
        path, method = request.url.path, request.method
        # Keep the experimental UI from mutating production execution controls or release infrastructure.
        if method not in ("GET", "HEAD", "OPTIONS") and path.startswith("/autopilot/api/"):
            forbidden = ("/start", "/stop", "/hyperai/", "/versions", "/release", "/selfdev", "/xbox/", "/gamestudio/")
            suffix = path.removeprefix("/autopilot/api")
            if any(suffix.startswith(item) for item in forbidden):
                return JSONResponse({"error": "experimental_scope", "message": "Use production NOVA for infrastructure and delivery controls."}, status_code=403)
            parts = suffix.strip("/").split("/")
            if len(parts) >= 3 and parts[:2] == ["agent", "tasks"] and parts[2].isdigit() and not plane.state(int(parts[2])):
                return JSONResponse({"error": "experimental_scope", "message": "Production task controls are unavailable in the SYNAPSE pilot."}, status_code=403)
            if len(parts) >= 2 and parts[0] == "tickets" and parts[1].isdigit():
                runs = plane.db.all("SELECT task_id FROM ticket_runs WHERE ticket_id=?", (int(parts[1]),))
                if not runs or not any(plane.state(r["task_id"]) for r in runs):
                    return JSONResponse({"error": "experimental_scope", "message": "Existing production requests remain on the production route."}, status_code=403)
        if path.startswith("/autopilot/api/") and not path.startswith("/autopilot/api/auth/"):
            try:
                await plane.refresh()
            except Exception as error:
                if method not in ("GET", "HEAD"):
                    if isinstance(error, ContractError):
                        return JSONResponse(error_body(error), status_code=error.status)
                    return JSONResponse({"error": "control_plane_unavailable", "message": "n8n configuration is unavailable; no execution was started."}, status_code=503)
        if method == "POST" and path in ("/autopilot/api/tickets", "/autopilot/api/agent/tasks"):
            from .auth import Auth, COOKIE
            native = Auth(plane.db)
            admin_secret = plane.agent.env.admin_header_secret
            supplied = request.headers.get("x-vellur-admin", "")
            via_admin = len(admin_secret) >= 24 and hmac.compare_digest(supplied.encode(), admin_secret.encode())
            if not via_admin and not native.session_valid(request.cookies.get(COOKIE)):
                return JSONResponse({"error": "login_required"}, status_code=401)
            key = request.headers.get("idempotency-key", "")
            if not 8 <= len(key) <= 180:
                return JSONResponse({"error": "idempotency_key_required", "message": "Provide an Idempotency-Key for request creation."}, status_code=400)
            raw = await request.body()
            digest = hashlib.sha256(path.encode() + b"\0" + raw).hexdigest()
            store_key = "synapse_admission_" + hashlib.sha256((path + key).encode()).hexdigest()
            async with admission_lock:
                saved = plane.db.kv_get(store_key)
                if saved:
                    if saved["digest"] != digest:
                        return JSONResponse({"error": "idempotency_conflict"}, status_code=409)
                    if "response" not in saved:
                        return JSONResponse({"error": "admission_pending", "message": "The original admission is pending; inspect its NOVA request before retrying."}, status_code=409)
                    return JSONResponse(saved["response"], status_code=saved["status"], headers={"Idempotency-Replayed": "true"})
                plane.db.kv_set(store_key, {"digest": digest, "created": time.time()})
            response = await call_next(request)
            body = b"".join([part async for part in response.body_iterator])
            try:
                content = json.loads(body)
                plane.db.kv_set(store_key, {"digest": digest, "created": time.time(), "response": content, "status": response.status_code})
            except ValueError:
                pass  # retain pending instead of risking duplicate execution after an ambiguous response
            headers = dict(response.headers)
            headers.pop("content-length", None)
            return Response(body, status_code=response.status_code, headers=headers, media_type="application/json")
        return await call_next(request)
