"""Separate entry point; no production DB, watchdog or legacy agent recovery."""
import asyncio
import json
import os
from pathlib import Path
import uvicorn
from fastapi.responses import JSONResponse

from .api import build_admin
from .config import Env
from .convergence import register
from .convergence_telegram import register as register_telegram
from .main import build


async def main():
    private = json.loads(Path(os.environ["CONVERGENCE_PRIVATE_FILE"]).read_text())
    os.environ["AUTOPILOT_ADMIN_SECRET"] = private["admin_secret"]
    ctrl = build(Env(live=False))
    if not ctrl.db.kv_get("admin_password"):
        ctrl.db.kv_set("admin_password", json.loads(Path('/run/password-verifier.json').read_text()))
    app = build_admin(ctrl)
    bridge = register(app, ctrl, private)
    register_telegram(app,bridge,private)

    @app.middleware("http")
    async def boundary(request, call_next):
        path = request.url.path
        if path.startswith("/autopilot/api/") and not path.startswith(("/autopilot/api/auth/", "/autopilot/api/convergence/")):
            return JSONResponse({"error": "managed_by_n8n", "editor": "https://n8n.vellurdigital.com"}, status_code=403)
        return await call_next(request)

    # A transport interruption never silently replays side effects after restart.
    ctrl.db.x("UPDATE cv_runs SET state='interrupted' WHERE state IN ('running','verifying')")
    try:
        await uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8080, log_level="warning", access_log=False)).serve()
    finally:
        await bridge.close()
        await app.state.agent.close()
        await ctrl.close()


if __name__ == "__main__":
    asyncio.run(main())
