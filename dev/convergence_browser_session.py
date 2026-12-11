"""One-hour test session for the isolated CONVERGENCE DB, never production.

Output is a credential: consume directly in the browser test process, never log it.
"""
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import time

path = Path('/var/lib/docker/volumes/nova-convergence_data/_data/autopilot.db')
assert path.is_file() and 'nova-convergence_data' in str(path)
db = sqlite3.connect(path)
row = db.execute("SELECT value FROM kv WHERE key='admin_sessions'").fetchone()
sessions = json.loads(row[0]) if row else {}
token = secrets.token_urlsafe(32)
sessions[hashlib.sha256(token.encode()).hexdigest()] = {'exp': time.time() + 3600, 'ip': 'convergence-browser-test'}
db.execute("INSERT INTO kv(key,value) VALUES('admin_sessions',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(sessions),))
db.commit()
db.close()
print(json.dumps({'name': 'vellur_ap', 'value': token, 'domain': 'nova-lab.vellurdigital.com',
                  'path': '/autopilot/', 'httpOnly': True, 'secure': True, 'sameSite': 'Strict'}))
