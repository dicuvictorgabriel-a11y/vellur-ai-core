"""Private browser-test input, from the exact Lab parent run. Never log its output."""
import json
from pathlib import Path
import re
import sqlite3
import sys

rid=sys.argv[1]
if not re.fullmatch(r'[0-9a-f]{32}',rid):raise SystemExit('invalid run id')
path=Path('/var/lib/docker/volumes/nova-convergence_data/_data/autopilot.db')
assert path.is_file() and 'nova-convergence_data' in str(path)
db=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
row=db.execute('SELECT project,agent_id,result FROM cv_runs WHERE id=?',(rid,)).fetchone();db.close()
assert row and row['project']==7 and row['agent_id']=='GXHGwomKEuYbdZNG'
result=json.loads(row['result']);assert result.get('verification',{}).get('verified')
print(json.dumps({'preview_url':result['preview_url']}))
