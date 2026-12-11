"""Private VPS checker: replay a live fixture delegation against a second root.

No bearer is printed. The real n8n root must reject before any file operation.
"""
import json,re,sqlite3,sys,time,urllib.request,urllib.error
from pathlib import Path
sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api
rid=sys.argv[1];assert re.fullmatch('[a-f0-9]{32}',rid)
db=sqlite3.connect('/var/lib/docker/volumes/nova-convergence_data/_data/autopilot.db');db.row_factory=sqlite3.Row
row=None
for _ in range(80):
    row=db.execute('SELECT * FROM cv_delegations WHERE run=?',(rid,)).fetchone()
    if row and row['root_execution']:break
    time.sleep(.15)
assert row and row['root_execution'],'fixture root was never claimed'
first=row['root_execution'];execution=api('GET','executions/'+first+'?includeData=true')
data=execution['data']['resultData']['runData']['Authenticated Lab fixture'][0]['data']['main'][0][0]['json']
token=data['body']['nova_delegation'];private=json.loads(Path('/opt/nova-convergence/private.json').read_text())
req=urllib.request.Request('http://127.0.0.1:5678/webhook/convergence/capability-acceptance',
    data=json.dumps({'request':'Rejected replay check','nova_delegation':token}).encode(),headers={'X-Convergence-Key':private['tool_key'],'Content-Type':'application/json'})
try:
    with urllib.request.urlopen(req,timeout=25) as response:response.read()
except urllib.error.HTTPError as error:error.read()
latest=api('GET','executions?limit=1&workflowId='+row['workflow'])['data'][0]
assert latest['id']!=first
replay=api('GET','executions/'+latest['id']+'?includeData=true')
err=replay['data']['resultData'].get('error',{})
assert latest['status']=='error' and err.get('node',{}).get('name')=='Verify Lab delegation'
assert str(err.get('httpCode'))=='403' or '403' in json.dumps(err)
assert db.execute('SELECT root_execution FROM cv_delegations WHERE run=?',(rid,)).fetchone()[0]==first
print(json.dumps({'foreign_root_rejected':True,'http_status':403,'root_execution':first,'replay_execution':latest['id'],'parent_task_id':rid,'project_id':row['project']}))
