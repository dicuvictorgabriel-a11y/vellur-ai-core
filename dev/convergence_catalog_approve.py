"""Explicit version-specific catalog approval through installed n8n public API.

Run only for the owner-reviewed exact version. Never publishes/edits a workflow.
Uses conditional update (not upsert), preserves schemas/policies and backs up row.
"""
import hashlib,json,sys,time
from pathlib import Path
sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api

sid,version=sys.argv[1:];root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text())
rows=api('GET','data-tables/'+private['service_table']+'/rows?limit=100')['data']
matches=[r for r in rows if r['service_id']==sid]
if len(matches)!=1:raise SystemExit('Expected exactly one existing service registration')
row=matches[0];workflow=api('GET','workflows/'+row['workflow_id'])
if workflow.get('activeVersionId')!=version:raise SystemExit('Explicit approved version is not the actual published version')
graph=workflow.get('activeVersion') or workflow;nodes=graph['nodes'];hooks=[n for n in nodes if n['type']=='n8n-nodes-base.webhook' and not n.get('disabled')]
if len(hooks)!=1 or hooks[0]['parameters'].get('authentication')!='headerAuth':raise SystemExit('Authenticated single webhook required')
policy=json.loads(row['input_schema']).get('x-nova-runtime')
if policy:
    guard=next((n for n in nodes if n['type']=='n8n-nodes-base.httpRequest' and n.get('parameters',{}).get('url')=='http://nova-convergence:8080/convergence/internal/capabilities/claim'),None)
    if not guard or graph['connections'].get(hooks[0]['name'],{}).get('main',[[]])[0]!=[{'node':guard['name'],'type':'main','index':0}]:raise SystemExit('Delegation guard must be the immediate entry gate')
    wrapper=api('GET','workflows/'+policy['wrapper'])
    if wrapper.get('activeVersionId')!=policy['version']:raise SystemExit('Runtime wrapper requires separate explicit approval')
def fingerprint(w):return hashlib.sha256(json.dumps({k:w[k] for k in ('nodes','connections','settings')},sort_keys=True).encode()).hexdigest()
before=fingerprint(workflow);folder=root/'backups'/('catalog-approve-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()));folder.mkdir(mode=0o700)
(folder/'row-before.json').write_text(json.dumps(row));(folder/'row-before.json').chmod(0o600)
changed=api('PATCH','data-tables/'+private['service_table']+'/rows/update',{'filter':{'type':'and','filters':[
    {'columnName':'id','condition':'eq','value':row['id']},{'columnName':'live_version','condition':'eq','value':row['live_version']}]},
    'data':{'live_version':version,'enabled':True,'approved':True},'returnData':True})
if not isinstance(changed,list) or len(changed)!=1 or changed[0]['id']!=row['id']:raise SystemExit('Catalog changed concurrently; reconcile without overwriting')
after=api('GET','workflows/'+row['workflow_id'])
if after['activeVersionId']!=version or fingerprint(after)!=before:raise SystemExit('Workflow changed concurrently; admission remains fail-closed on release mismatch')
print(json.dumps({'service_id':sid,'approved_version':version,'workflow_unchanged':True,'workflow_sha256':before,'previous_version':row['live_version']}))
