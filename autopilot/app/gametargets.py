"""Measurable game targets (docs/GAME-STUDIO.md, "Agent playtests").

A Unity game declares its acceptance numbers in `nova-game.json` next to `Assets/`:

    {"targets": {"frame_ms.p95": {"max": 16.7}, "combat.hitstop_ms.p50": {"min": 50, "max": 120},
                 "shot.*.magenta": {"max": 0.01}},
     "playtest": {"filter_type": "all", "modes": ["EditMode", "PlayMode"], "timeout": 900}}

The numbers come only from NovaMetrics running inside the owner's real Unity Editor (a trusted relay result), never from
the agent. NOVA's defaults below always apply (a project may tighten or relax them). `agent/nova-director` carries a copy
of `evaluate` for the agent's own runs; both are tested to agree.
"""
from __future__ import annotations

import fnmatch
import json
import re

KEY_RE = re.compile(r"^[A-Za-z0-9_.:*-]{1,80}$")
DEFAULTS = {
    "console.exceptions": {"max": 0},       # exceptions logged while the tests played
    "physics.nan": {"max": 0},              # rigid bodies with NaN/inf position or velocity
    "physics.fast": {"max": 0},             # bodies faster than NovaMetrics.FastSpeed (explosions)
    "shot.*.black": {"max": 0.95},          # share of near-black pixels in a capture
    "shot.*.white": {"max": 0.95},          # share of blown-out pixels
    "shot.*.magenta": {"max": 0.01},        # Unity's missing-shader pink
    "shot.*.frozen": {"max": 0},            # identical to the previous capture although time passed
}


def load(text: str | None) -> dict:
    """nova-game.json → {"targets": {...}, "playtest": {...}, "declared": bool}; invalid entries are dropped."""
    try:
        doc = json.loads(text) if text else {}
    except ValueError:
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    targets = dict(DEFAULTS)
    for k, v in (doc.get("targets") or {}).items() if isinstance(doc.get("targets"), dict) else []:
        if not KEY_RE.match(str(k)) or not isinstance(v, dict):
            continue
        t = {b: float(v[b]) for b in ("min", "max") if isinstance(v.get(b), (int, float)) and not isinstance(v.get(b), bool)}
        if t:
            targets[str(k)] = t
    pt = doc.get("playtest") if isinstance(doc.get("playtest"), dict) else {}
    return {"targets": targets, "playtest": pt, "declared": bool(doc.get("targets"))}


def evaluate(metrics: dict | None, targets: dict) -> list:
    """Each target against the measured metrics: ok / failed / missing. A wildcard target applies to every matching
    metric and is skipped when none exists (no capture taken); a plain target without a value is "missing"."""
    metrics = metrics or {}
    out = []
    for key, lim in sorted(targets.items()):
        keys = sorted(k for k in metrics if fnmatch.fnmatchcase(k, key)) if "*" in key else [key]
        if "*" in key and not keys:
            continue
        for k in keys:
            v = metrics.get(k)
            if k not in metrics:
                state = "missing" if key not in DEFAULTS else None
                if state:
                    out.append({"key": k, "value": None, **lim, "state": state})
                continue
            if v is None:                           # NaN / inf reported by the game
                out.append({"key": k, "value": None, **lim, "state": "failed"})
                continue
            bad = ("min" in lim and v < lim["min"]) or ("max" in lim and v > lim["max"])
            out.append({"key": k, "value": v, **lim, "state": "failed" if bad else "ok"})
    return out


def describe(row: dict) -> str:
    rng = (f"≥ {row['min']:g}" if "min" in row else "") + (" and " if "min" in row and "max" in row else "") + \
          (f"≤ {row['max']:g}" if "max" in row else "")
    val = "no value" if row.get("value") is None else f"{row['value']:g}"
    return f"{row['key']} = {val} (target {rng})"
