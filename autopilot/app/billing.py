"""Wallet & Usage: provider balances read through official APIs, server side only.

OpenRouter (documented endpoints, called with the key the owner saved in Models):
  GET {base}/credits → {"data": {"total_credits", "total_usage"}}   account-level prepaid credits and usage
  GET {base}/key     → {"data": {"label", "limit", "usage", "limit_remaining", "is_free_tier", ...}}  this key

Nothing here buys credits or touches payment: NOVA shows the balance, warns when it is low, and links to the
provider's own billing page. Other providers publish no balance API that NOVA uses; they are listed as such.
The API key is never returned, logged or included in errors.
"""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI

BILLING_PAGES = {"openrouter": "https://openrouter.ai/settings/credits"}
CACHE_S = 120
LOW_CREDIT_USD = 5.0


def _num(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


class Billing:
    def __init__(self, router):
        self.router = router
        self._cache: dict[str, tuple[float, dict]] = {}

    async def _get(self, url: str, key: str) -> tuple[int, dict]:
        r = await self.router.client.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=15)
        try:
            body = r.json()
        except ValueError:
            body = {}
        return r.status_code, body if isinstance(body, dict) else {}

    async def _openrouter(self, base: str, key: str) -> dict:
        out: dict[str, Any] = {"supports_balance": True, "balance": None, "key": None, "errors": []}
        try:
            code, body = await self._get(f"{base}/credits", key)
            data = body.get("data") or {}
            if code == 200 and "total_credits" in data:
                total, used = _num(data.get("total_credits")), _num(data.get("total_usage"))
                out["balance"] = {"total_credits": total, "total_usage": used,
                                  "available": round(total - used, 4) if total is not None and used is not None else None}
            else:
                out["errors"].append(f"credits: HTTP {code}" + (" (this key cannot read the account balance)" if code in (401, 403) else ""))
        except Exception as e:  # noqa: BLE001 — network problems are reported, never raised to the page
            out["errors"].append(f"credits: {e.__class__.__name__}")
        try:
            code, body = await self._get(f"{base}/key", key)
            data = body.get("data") or {}
            if code == 200 and data:
                out["key"] = {k: data.get(k) for k in ("label", "limit", "usage", "limit_remaining", "is_free_tier",
                                                       "usage_daily", "usage_weekly", "usage_monthly")}
                if out["key"].get("label"):
                    # Labels can contain part of the key on some accounts: keep only a short, safe hint.
                    out["key"]["label"] = str(out["key"]["label"])[:24]
            else:
                out["errors"].append(f"key: HTTP {code}")
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"key: {e.__class__.__name__}")
        avail = (out["balance"] or {}).get("available")
        remaining = (out["key"] or {}).get("limit_remaining")
        lows = [v for v in (avail, _num(remaining)) if v is not None]
        out["low"] = bool(lows) and min(lows) < LOW_CREDIT_USD
        return out

    async def overview(self, refresh: bool = False) -> dict:
        providers = []
        for p in self.router.providers().values():
            key = self.router.key(p["name"])
            entry = {"name": p["name"], "display": p["display"], "enabled": p["enabled"], "key_set": bool(key),
                     "plan": p["plan"], "billing_url": BILLING_PAGES.get(p["name"], ""), "supports_balance": False}
            host = urlparse(p["base_url"]).hostname or ""
            if p["name"] == "openrouter" and key and host == "openrouter.ai":
                cached = self._cache.get(p["name"])
                if cached and not refresh and time.time() - cached[0] < CACHE_S:
                    data = cached[1]
                else:
                    data = await self._openrouter(p["base_url"], key)
                    data["checked_at"] = time.time()
                    self._cache[p["name"]] = (time.time(), data)
                entry.update(data)
            elif key:
                entry["note"] = "No balance API is used for this provider; spending is tracked from NOVA's own records."
            if key or p["name"] == "openrouter":
                providers.append(entry)
        return {"providers": providers, "low_credit_usd": LOW_CREDIT_USD,
                "topup": "Credits are bought on the provider's own site. NOVA never stores payment details."}


def register(app: FastAPI, router, admin) -> Billing:
    svc = Billing(router)

    @app.get("/autopilot/api/billing", dependencies=[Depends(admin)])
    async def billing(refresh: bool = False):
        return await svc.overview(refresh)

    return svc
