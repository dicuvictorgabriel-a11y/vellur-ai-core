"""SYNAPSE v1 wire contract. Pure validation; no network, executor or provider calls."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time

from .agent import AgentError
from . import workflow as wfi
from .settings import _routes

VERSION = 1
CONFIG_SCHEMA = 1
MAX_CONTINUATIONS = 2
MAX_CORRECTIONS = 3
OWNED = frozenset({"routes", "routing_mode", "agent_quality_corrections",
                   "agent_workflow_intelligence", "agent_design_intelligence"})
ACTIONS = frozenset({"prepare", "execute", "status", "finalize", "validate"})


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class ContractError(AgentError):
    def __init__(self, code, message, status=400, *, field="", retryable=False):
        super().__init__(code, message, status)
        self.details = [{"field": field, "code": code, "message": message}] if field else []
        self.retryable = retryable


class ConfigurationError(ValueError):
    def __init__(self, field, message):
        super().__init__(f"{field}: {message}")
        self.details = [{"field": field, "code": "invalid_configuration", "message": message}]


def invalid(field, message):
    raise ConfigurationError(field, message)


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def validate(raw):
    """Validate every editable shape before hashing; never echo prompts, keys or raw values in errors."""
    if not isinstance(raw, dict):
        invalid("config", "must be an object")
    value = copy.deepcopy(raw)
    if type(value.get("schema")) is not int or value["schema"] != CONFIG_SCHEMA:
        invalid("schema", "unsupported configuration schema; expected 1")
    settings = value.get("settings")
    if not isinstance(settings, dict) or set(settings) != OWNED:
        invalid("settings", "must match the declared ownership matrix")
    try:
        settings["routes"] = _routes(settings["routes"])
    except ValueError:
        invalid("settings.routes", "invalid role or provider:model target")
    if settings["routing_mode"] not in ("manual", "auto", "economy", "balanced", "quality"):
        invalid("settings.routing_mode", "unsupported routing mode")
    if not integer(settings["agent_quality_corrections"], 0, MAX_CORRECTIONS):
        invalid("settings.agent_quality_corrections", "must be an integer from 0 to 3")
    for key in ("agent_workflow_intelligence", "agent_design_intelligence"):
        if type(settings[key]) is not bool:
            invalid("settings." + key, "must be a boolean")
    for key in ("system_prompt", "visual_prompt"):
        if not isinstance(value.get(key), str) or not 20 <= len(value[key]) <= 20000:
            invalid(key, "must contain 20 to 20000 characters")
    if not integer(value.get("max_continuations"), 0, MAX_CONTINUATIONS):
        invalid("max_continuations", "must be an integer from 0 to 2")
    tools = value.get("allowed_tools")
    if not isinstance(tools, list) or any(not isinstance(t, str) or t != "rea" for t in tools):
        invalid("allowed_tools", "must be a list of installed optional tools (rea)")
    memory = value.get("memory")
    if not isinstance(memory, dict) or type(memory.get("enabled")) is not bool:
        invalid("memory.enabled", "must be a boolean")
    for key, low, high in (("records", 1, 12), ("characters", 1000, 12000)):
        if not integer(memory.get(key), low, high):
            invalid("memory." + key, f"must be an integer from {low} to {high}")
    wf = value.get("classification")
    if not isinstance(wf, dict) or not isinstance(wf.get("classes"), list) or not 1 <= len(wf["classes"]) <= 40:
        invalid("classification.classes", "must contain 1 to 40 profiles")
    known, ids = set(wfi.skill_ids()), set()

    def strings(items, field, allowed=None):
        if not isinstance(items, list) or any(not isinstance(x, str) or not x or len(x) > 500 for x in items):
            invalid(field, "must be a list of non-empty strings")
        if allowed is not None and set(items) - allowed:
            invalid(field, "contains an unavailable selection")

    for i, profile in enumerate(wf["classes"]):
        path = f"classification.classes.{i}"
        if not isinstance(profile, dict):
            invalid(path, "must be an object")
        pid = profile.get("id")
        if not isinstance(pid, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", pid) or pid in ids:
            invalid(path + ".id", "must be a unique profile identifier")
        ids.add(pid)
        for key in ("title", "guidance"):
            if not isinstance(profile.get(key), str) or not profile[key]:
                invalid(path + "." + key, "must be a non-empty string")
        strings(profile.get("skills"), path + ".skills", known)
        strings(profile.get("stages"), path + ".stages", set(wfi.STAGE_ORDER))
        match = profile.get("match")
        if not isinstance(match, dict):
            invalid(path + ".match", "must be an object")
        for key in ("keywords", "ticket_types", "ignore", "unless"):
            strings(match.get(key, []), path + ".match." + key)
        if "max_chars" in match and not integer(match["max_chars"], 1, 200000):
            invalid(path + ".match.max_chars", "must be a positive integer")
        conditional = profile.get("conditional", {})
        if not isinstance(conditional, dict) or set(conditional) - set(wfi.STAGE_ORDER) or any(not isinstance(x, str) for x in conditional.values()):
            invalid(path + ".conditional", "must map known stages to instructions")
        if "visual" in profile and type(profile["visual"]) is not bool:
            invalid(path + ".visual", "must be a boolean")
        contextual = profile.get("contextual_skills", [])
        if not isinstance(contextual, list):
            invalid(path + ".contextual_skills", "must be a list")
        for j, entry in enumerate(contextual):
            if not isinstance(entry, dict) or not isinstance(entry.get("skill"), str) or entry["skill"] not in known:
                invalid(path + f".contextual_skills.{j}", "must select an installed skill")
            for key in ("keywords", "requires", "unless"):
                strings(entry.get(key, []), path + f".contextual_skills.{j}." + key)
    if not isinstance(wf.get("default_class"), str) or wf["default_class"] not in ids:
        invalid("classification.default_class", "must name an existing profile")
    try:
        mods = [wf["modifiers"]["large"], wf["modifiers"]["visual"]["small"], wf["modifiers"]["visual"]["full"]]
    except (KeyError, TypeError):
        invalid("classification.modifiers", "large and both visual modifiers are required")
    for i, mod in enumerate(mods):
        if not isinstance(mod, dict):
            invalid("classification.modifiers", "must contain objects")
        strings(mod.get("skills"), f"classification.modifiers.{i}.skills", known)
        strings(mod.get("stages_add"), f"classification.modifiers.{i}.stages_add", set(wfi.STAGE_ORDER))
    # Native parser: exercise default, each class, visual and large branches without model calls.
    try:
        wfi.classify("SYNAPSE configuration validation", spec=wf)
        for profile in wf["classes"]:
            probe = dict(wf, default_class=profile["id"], classes=[dict(profile, match={})])
            for design, count in ((False, 0), (True, 7)):
                wfi.classify("SYNAPSE configuration validation", criteria=count, design=design, spec=probe)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        invalid("classification", "cannot be consumed by the installed NOVA classifier")
    value.setdefault("release", "SYNAPSE pilot")
    if not isinstance(value["release"], str) or not 1 <= len(value["release"]) <= 200:
        invalid("release", "must contain 1 to 200 characters")
    source = value.pop("source", {})
    if not isinstance(source, dict):
        invalid("source", "must be an object")
    try:
        digest = hashlib.sha256(canonical(value).encode()).hexdigest()
    except (ValueError, TypeError):
        invalid("config", "must contain finite JSON values")
    return {"config": value, "digest": digest, "source": source, "captured_at": time.time()}


def request_body(action, body):
    if action not in ACTIONS:
        raise ContractError("not_found", "Unknown SYNAPSE action.", 404)
    if not isinstance(body, dict):
        raise ContractError("invalid_request", "Body must be a JSON object.", field="body")
    version = body.get("contract_version", VERSION)
    if type(version) is not int or version != VERSION:
        raise ContractError("unsupported_contract_version", "Supported contract_version: 1.", 409, field="contract_version")
    out = {"contract_version": version}
    if action == "validate":
        if "config" not in body:
            raise ContractError("invalid_request", "config is required.", field="config")
        return {**out, "config": body["config"]}
    tid = body.get("task_id")
    # Numeric strings were accepted by v0; retain that compatibility without bool/float coercion.
    if isinstance(tid, str) and re.fullmatch(r"[1-9][0-9]{0,17}", tid):
        tid = int(tid)
    if not integer(tid, 1, 2**63 - 1):
        raise ContractError("invalid_request", "task_id must be a positive integer.", field="task_id")
    out["task_id"] = tid
    for key in ("run", "initial_run"):
        if key in body:
            if not integer(body[key], 1, 2**31 - 1):
                raise ContractError("invalid_request", key + " must be a positive integer.", field=key)
            out[key] = body[key]
    if "config_digest" in body or action == "prepare":
        digest = body.get("config_digest")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ContractError("invalid_request", "config_digest must be a lowercase SHA-256 digest.", field="config_digest")
        out["config_digest"] = digest
    if "execution_id" in body or action != "status":
        eid = body.get("execution_id")
        if type(eid) is int and eid > 0:
            eid = str(eid)
        if not isinstance(eid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", eid) or eid.lower() in ("undefined", "null", "nan"):
            raise ContractError("invalid_request", "execution_id must identify the n8n execution.", field="execution_id")
        out["execution_id"] = eid
    if action == "execute":
        if body.get("mode") not in ("initial", "continue", "correct"):
            raise ContractError("invalid_request", "mode must be initial, continue or correct.", field="mode")
        key = body.get("idempotency_key")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,179}", key) or any(p.lower() in ("undefined", "null", "nan") for p in re.split(r"[:./@-]", key)):
            raise ContractError("invalid_request", "Provide a stable idempotency_key without undefined/null values.", field="idempotency_key")
        out.update(mode=body["mode"], idempotency_key=key)
    return out


def error_body(error):
    return {"contract_version": VERSION, "error": error.code, "message": error.message,
            "details": getattr(error, "details", []), "retryable": getattr(error, "retryable", False)}


def describe():
    return {"contract_version": VERSION, "supported_contract_versions": [VERSION], "config_schema": CONFIG_SCHEMA,
            "legacy_requests_without_version": True, "authentication": "X-Synapse-Token",
            "actions": sorted(ACTIONS), "hard_limits": {"max_continuations": MAX_CONTINUATIONS, "max_corrections": MAX_CORRECTIONS},
            "limits_source": "immutable per-request n8n configuration snapshot",
            "poll_interval_seconds": 5}
