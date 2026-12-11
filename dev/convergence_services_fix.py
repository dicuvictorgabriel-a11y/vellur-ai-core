"""Correct only our two new service drafts, publish B and approve that exact release."""
import json,sys
from pathlib import Path
sys.path.insert(0,'/opt/nova-synapse')
from n8n_api import api
root=Path('/opt/nova-convergence');ids=json.loads((root/'service-ids.json').read_text())
rows=api('GET','data-tables/'+ids['table_id']+'/rows?limit=100')
print('Registry response shape:',list(rows))
rows=rows.get('data',rows.get('rows',[]))
assert isinstance(rows,list)
for entry in ids['services']:
    w=api('GET','workflows/'+entry['workflow_id'])
    n=next(n for n in w['nodes'] if n['id']=='format')
    if n['parameters'].get('mode')=='manual':continue
    prefix='Notă: ' if entry['service_id']=='workspace.note' else 'De verificat: '
    n['parameters']={'mode':'manual','includeOtherFields':False,'assignments':{'assignments':[
        {'id':'service','name':'service_id','value':entry['service_id'],'type':'string'},
        {'id':'text','name':'text','value':'={{ '+json.dumps(prefix)+' + $json.body.idea }}','type':'string'},
        {'id':'project','name':'project_id','value':'={{ $json.body.project_id }}','type':'number'},
        {'id':'request','name':'request_id','value':'={{ $json.body.request_id }}','type':'string'},
        {'id':'release','name':'release','value':'B','type':'string'}]},'options':{}}
    saved=api('PUT','workflows/'+w['id'],{k:w[k] for k in ('name','nodes','connections','settings')})
    live=api('POST','workflows/'+w['id']+'/activate',{'versionId':saved['versionId']})
    old=next(r for r in rows if r['service_id']==entry['service_id'])
    row={k:v for k,v in old.items() if k not in ('id','createdAt','updatedAt')}
    row['live_version']=live['activeVersionId']
    api('POST','data-tables/'+ids['table_id']+'/rows',{'data':[row]})
    entry['version']=row['live_version']
    print(json.dumps(entry))
(root/'service-ids.json').write_text(json.dumps(ids,indent=2))
