"""Where an agent task's time went (owner report 2026-12-06: "agents seem to work doing nothing for long periods").

Facts only, from what NOVA already records:
  * model requests: the router's `usage` rows for the task's tag (`ts` = when the reply ended, `latency_ms`);
  * tool calls: `tool` events (OpenCode's own start/end, kept as `ms`; older events only have the import time);
  * run boundaries: `status` events ("Agent started" / "Agent continues"), `report` events, and the task's end.

Every second of a run is classified as model (a request in flight), tool (a tool running), or idle (neither). Idle
stretches are listed with what happened right before and after, so a gap can be explained from the record instead
of guessed. Event timestamps are when the controller imported them (it polls the runner every few seconds), so short
gaps (< MIN_GAP seconds) are not reported.
"""
from __future__ import annotations

from typing import Iterable

MIN_GAP = 30.0
SLOW_REQUEST = 120.0


def _union(iv: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(i for i in iv if i[1] > i[0]):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _clip(iv: Iterable[tuple[float, float]], lo: float, hi: float) -> list[tuple[float, float]]:
    return [(max(a, lo), min(b, hi)) for a, b in iv if b > lo and a < hi]


def _length(iv: list[tuple[float, float]]) -> float:
    return sum(b - a for a, b in iv)


def _label(e: dict) -> str:
    d = e.get("data") or {}
    k = e["kind"]
    if k == "tool":
        return f"tool {d.get('tool', '?')}: {str(d.get('title') or '')[:80]}".strip()
    if k in ("status", "notice", "raw", "text"):
        return f"{k}: {str(d.get('text') or '')[:100]}"
    if k == "error":
        return f"error: {str(d.get('message') or '')[:100]}"
    return k


def analyse(task: dict, events: list[dict], usage: list[dict]) -> dict:
    """task: {started, ended, state}; events: [{ts, run, kind, data}] in order; usage: [{ts, latency_ms, ok, status,
    out_tokens, model, provider, error}]."""
    if not task.get("started"):
        return {"available": False, "why": "the task has not started"}
    end = float(task.get("ended") or (events[-1]["ts"] if events else task["started"]))
    # Run windows: a run starts with its "Agent started/continues" status and ends at its report (or the task end).
    runs: dict[int, list[float]] = {}
    for e in events:
        r = int(e.get("run") or 1)
        txt = str((e.get("data") or {}).get("text") or "")
        if e["kind"] == "status" and txt.startswith(("Agent started", "Agent continues")):
            if r not in runs:
                runs[r] = [e["ts"], end]
        elif e["kind"] == "report" and r in runs:
            runs[r][1] = e["ts"]
    if not runs:
        runs = {1: [float(task["started"]), end]}
    model_iv = [(float(u["ts"]) - (u.get("latency_ms") or 0) / 1000.0, float(u["ts"])) for u in usage]
    tool_iv = []
    for e in events:
        if e["kind"] == "tool":
            ms = (e.get("data") or {}).get("ms")
            if isinstance(ms, (int, float)) and ms > 0:
                tool_iv.append((e["ts"] - ms / 1000.0, e["ts"]))
    model_u, tool_u = _union(model_iv), _union(tool_iv)
    busy_u = _union(model_u + tool_u)

    out_runs, gaps = [], []
    totals = {"wall": 0.0, "model": 0.0, "tool_only": 0.0, "idle": 0.0}
    for r, (lo, hi) in sorted(runs.items()):
        wall = max(0.0, hi - lo)
        model = _length(_clip(model_u, lo, hi))
        busy = _length(_clip(busy_u, lo, hi))
        totals["wall"] += wall
        totals["model"] += model
        totals["tool_only"] += busy - model
        totals["idle"] += wall - busy
        out_runs.append({"run": r, "seconds": round(wall), "model_s": round(model), "tool_only_s": round(busy - model),
                         "idle_s": round(wall - busy)})
        cur = lo
        for a, b in _clip(busy_u, lo, hi) + [(hi, hi)]:
            if a - cur >= MIN_GAP:
                before = [e for e in events if e["ts"] <= cur + 1 and int(e.get("run") or 1) == r][-1:]
                after = [e for e in events if e["ts"] >= a - 1 and int(e.get("run") or 1) == r][:1]
                gaps.append({"run": r, "start_offset_s": round(cur - lo), "seconds": round(a - cur),
                             "before": _label(before[0]) if before else "run start",
                             "after": _label(after[0]) if after else "run end"})
            cur = max(cur, b)
    slow = sorted(({"seconds": round((u.get("latency_ms") or 0) / 1000), "model": f"{u.get('provider')}:{u.get('model')}",
                    "ok": bool(u.get("ok")), "status": u.get("status"), "out_tokens": u.get("out_tokens") or 0,
                    "error": str(u.get("error") or "")[:160]}
                   for u in usage if (u.get("latency_ms") or 0) / 1000.0 >= SLOW_REQUEST),
                  key=lambda x: -x["seconds"])[:10]
    per_model: dict[str, dict] = {}
    for u in usage:
        m = per_model.setdefault(f"{u.get('provider')}:{u.get('model')}", {"requests": 0, "failed": 0, "seconds": 0.0, "out_tokens": 0})
        m["requests"] += 1
        m["failed"] += 0 if u.get("ok") else 1
        m["seconds"] += (u.get("latency_ms") or 0) / 1000.0
        m["out_tokens"] += int(u.get("out_tokens") or 0)
    for m in per_model.values():
        m["tokens_per_s"] = round(m["out_tokens"] / m["seconds"], 1) if m["seconds"] else None
        m["seconds"] = round(m["seconds"])
    gaps.sort(key=lambda g: -g["seconds"])
    verify_s = max(0.0, end - max(hi for _, hi in runs.values())) if task.get("ended") else None
    wall = totals["wall"] or 1.0
    return {
        "available": True,
        "runs": out_runs,
        "seconds": {k: round(v) for k, v in totals.items()},
        "share": {k: round(100 * v / wall) for k, v in totals.items() if k != "wall"},
        "after_last_run_s": round(verify_s) if verify_s is not None else None,
        "idle_gaps": gaps[:12],
        "slow_requests": slow,
        "models": per_model,
        "failed_requests": sum(1 for u in usage if not u.get("ok")),
        "tool_timing_known": sum(1 for e in events if e["kind"] == "tool" and isinstance((e.get("data") or {}).get("ms"), (int, float))),
        "note": "model = a request to the model was in flight; tool_only = a tool ran with no request in flight; idle = "
                "neither (event times are import times, a few seconds late).",
    }
