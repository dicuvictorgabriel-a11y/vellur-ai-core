"""Server-only rollout settings; never print private data."""
import json,sys
from pathlib import Path
root=Path('/opt/nova-convergence');path=root/'private.json';p=json.loads(path.read_text())
p['public_origin']='https://nova-lab.vellurdigital.com'
p['data_dir']='/data'
p['worker_socket']='/run/executor/api.sock'
p['worker_url']='http://executor'
p['synapse_key']=Path('/opt/nova-n8n/secrets/synapse_token').read_text().strip()
if len(sys.argv)>1:
    if not sys.argv[1].isdigit():raise SystemExit('numeric Telegram owner required')
    p['telegram_owner_id']=sys.argv[1]
path.write_text(json.dumps(p));path.chmod(0o400)
print('Private transport settings updated; no secret values exported')
