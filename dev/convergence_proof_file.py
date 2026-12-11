"""Read the actual proof artifact for independent browser verification; stdout is HTML only."""
import json
from pathlib import Path
import urllib.request
root = Path('/opt/nova-convergence')
p = json.loads((root / 'private.json').read_text())
req = urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/files/1/index.html',
                             headers={'X-Vellur-Admin': p['admin_secret']})
with urllib.request.urlopen(req, timeout=15) as response:
    print(response.read().decode())
