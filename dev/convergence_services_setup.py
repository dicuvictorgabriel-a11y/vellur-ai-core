"""Register approved native services, without touching existing Telegram workflows."""
import json,sys
from pathlib import Path
sys.path.insert(0,'/opt/nova-synapse')
from n8n_api import api
root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text());ids=json.loads((root/'native-ids.json').read_text())
if private.get('service_table'):
    print(json.dumps({'service_table':private['service_table'],'already_registered':True}));raise SystemExit()
table=api('POST','data-tables',{'name':'CONVERGENCE approved services','columns':[
    {'name':n,'type':t} for n,t in [('service_id','string'),('title','string'),('description','string'),
    ('workflow_id','string'),('live_version','string'),('input_schema','string'),('enabled','boolean'),('approved','boolean')]]})
receipts=[]
for sid,title,description,prefix in [('workspace.note','Notă de proiect','Transformă o idee într-o notă, direct în n8n.','Notă'),
    ('workspace.checklist','Listă de verificare','Creează o listă simplă pentru următorul pas.','De verificat')]:
    nodes=[{'id':'input','name':'Authenticated service request','type':'n8n-nodes-base.webhook','typeVersion':2.1,'position':[0,0],
        'parameters':{'httpMethod':'POST','path':'convergence/services/'+sid,'authentication':'headerAuth','responseMode':'responseNode','options':{}},
        'credentials':{'httpHeaderAuth':{'id':ids['runtime_credential_id'],'name':'CONVERGENCE experimental executor'}}},
        {'id':'format','name':'Owner editable service behavior','type':'n8n-nodes-base.set','typeVersion':3.4,'position':[260,0],
         'parameters':{'mode':'manual','includeOtherFields':False,'assignments':{'assignments':[
             {'id':'service','name':'service_id','value':sid,'type':'string'},
             {'id':'text','name':'text','value':'={{ '+json.dumps(prefix+': ')+' + $json.body.idea }}','type':'string'},
             {'id':'project','name':'project_id','value':'={{ $json.body.project_id }}','type':'number'},
             {'id':'request','name':'request_id','value':'={{ $json.body.request_id }}','type':'string'},
             {'id':'release','name':'release','value':'A','type':'string'}]},'options':{}}},
        {'id':'response','name':'Return actual service result','type':'n8n-nodes-base.respondToWebhook','typeVersion':1.4,'position':[520,0],
         'parameters':{'respondWith':'json','responseBody':'={{ $json }}','options':{}}}]
    workflow=api('POST','workflows',{'name':'CONVERGENCE · '+title,'nodes':nodes,'connections':{
        nodes[0]['name']:{'main':[[{'node':nodes[1]['name'],'type':'main','index':0}]]},
        nodes[1]['name']:{'main':[[{'node':nodes[2]['name'],'type':'main','index':0}]]}},
        'settings':{'executionOrder':'v1','saveDataSuccessExecution':'all','saveDataErrorExecution':'all'}})
    live=api('POST','workflows/'+workflow['id']+'/activate',{'versionId':workflow['versionId']})
    row={'service_id':sid,'title':title,'description':description,'workflow_id':workflow['id'],
        'live_version':live.get('activeVersionId') or workflow['versionId'],
        'input_schema':json.dumps({'type':'object','additionalProperties':False,'properties':{'idea':{'type':'string','title':'Ideea ta','maxLength':2000}},'required':['idea']}),
        'enabled':True,'approved':True}
    api('POST','data-tables/'+table['id']+'/rows',{'data':[row]})
    receipts.append({'service_id':sid,'workflow_id':workflow['id'],'version':row['live_version']})
private['service_table']=table['id']
(root/'private.json').write_text(json.dumps(private))
(root/'service-ids.json').write_text(json.dumps({'table_id':table['id'],'services':receipts},indent=2))
print(json.dumps({'table_id':table['id'],'services':receipts}))
