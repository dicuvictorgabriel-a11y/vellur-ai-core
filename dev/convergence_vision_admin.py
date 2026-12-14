"""Owner-only local maintenance, without printing keys or bypassing n8n approvals."""
import json
from pathlib import Path
import sys
import urllib.request

root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text());identity=json.loads((root/'vision-identity.json').read_text())
action=sys.argv[1]
if action not in ('revoke','approve','grant-agent'):raise SystemExit('Use revoke, approve or grant-agent <n8n agent id>')
if action=='grant-agent':
    # The agent works in its own isolated workspaces; it never shares the scope project.
    if len(sys.argv)!=3:raise SystemExit('Use grant-agent <n8n agent id>')
    body={'agent_id':sys.argv[2]};action='agents'
else:
    body={'workflow_version':identity['workflow_version']} if action=='approve' else {}
req=urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/runtime-scopes/'+identity['scope_id']+'/'+action,
    data=json.dumps(body).encode(),headers={'X-Vellur-Admin':private['admin_secret'],'X-Vellur-Request':'1','Content-Type':'application/json'})
with urllib.request.urlopen(req,timeout=20) as r:print(json.dumps(json.load(r)))
