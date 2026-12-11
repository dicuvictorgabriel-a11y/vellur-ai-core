"""Trusted independent acceptance test, outside the agent's execution container."""
import base64,json,subprocess
from pathlib import Path
root=Path('/opt/nova-convergence')
cookie=subprocess.check_output(['python3','/tmp/convergence_browser_session.py'])
result=subprocess.run(['docker','run','--rm','-i','--network','nova-n8n_default','--user','10001',
    '--memory','512m','--cpus','0.5','--pids-limit','192','--cap-drop','ALL','--security-opt','no-new-privileges:true',
    '--tmpfs','/tmp:size=96m,exec','--env','NODE_PATH=/usr/local/lib/node_modules',
    '--env','PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers',
    '-v','/opt/nova-convergence/source/dev/convergence_vps_browser.cjs:/probe.cjs:ro',
    '--entrypoint','node','vellur-ai-core/agent:local','/probe.cjs'],input=cookie,capture_output=True,timeout=60)
try:
    evidence=json.loads(result.stdout)
except ValueError:
    print(result.stderr.decode()[-1500:]);raise SystemExit(1)
if evidence.get('screenshot'):
    (root/'native-proof-chromium.png').write_bytes(base64.b64decode(evidence.pop('screenshot')))
(root/'native-proof-browser.json').write_text(json.dumps(evidence,indent=2))
print(json.dumps(evidence))
raise SystemExit(0 if evidence.get('passed') else 1)
