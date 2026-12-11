"""Separate canary entry point; never recovers, restarts or replaces production tasks."""
import asyncio
import os
from pathlib import Path

import uvicorn

from .api import build_admin
from .main import build
from .config import Env
from .proxy import build_proxy
from .synapse import ControlPlane, SynapseAgent, SynapseRouter, register
from .synapse_db import SynapseDB


async def main():
    # No GPU lifecycle watchdog or paid instance creation in this experimental process.
    env = Env(live=False)
    database = SynapseDB(os.path.join(env.data_dir, "autopilot.db"), os.environ["SYNAPSE_NOVA_AUTHORITY_DB"])
    ctrl = build(env, db=database)
    plane = ControlPlane(ctrl.db, os.environ["SYNAPSE_N8N_WEBHOOK_BASE"],
                         Path(os.environ["SYNAPSE_SERVICE_KEY_FILE"]).read_text().strip())
    await plane.refresh(force=True)
    ctrl.settings.control_plane = plane
    router = SynapseRouter(ctrl, plane)
    agent = SynapseAgent(ctrl, router, plane)
    app = build_admin(ctrl, router=router, agent=agent)
    register(app, plane)
    await agent.recover_synapse()
    servers = [uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8080, log_level="warning", access_log=False, proxy_headers=False)),
               uvicorn.Server(uvicorn.Config(build_proxy(ctrl, router=router), host="0.0.0.0", port=8000, log_level="warning", access_log=False))]
    try:
        await asyncio.gather(*(s.serve() for s in servers))
    finally:
        await agent.close()
        await plane.close()
        await ctrl.close()


if __name__ == "__main__":
    asyncio.run(main())
