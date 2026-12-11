"""Register a deterministic real n8n/Godot acceptance service. No AI nodes.

Uses the exact shared Lab apply and runtime adapters used by the creative pipeline.
Only a dedicated newly-created acceptance project is permitted by the test driver.
"""
import ast
import json
from pathlib import Path
import sys
sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api
ROOT=Path('/opt/nova-convergence');state=json.loads((ROOT/'capability-identity.json').read_text());private=json.loads((ROOT/'private.json').read_text())
receipt=ROOT/'capability-fixture.json'
if receipt.exists():print(receipt.read_text());raise SystemExit()
source=ast.parse((ROOT/'source/dev/convergence_vision_check.py').read_text());constants={}
for n in source.body:
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in ('project','scene','script','preset'):
        constants[n.targets[0].id]=ast.literal_eval(n.value)
files=[{'path':p,'content':constants[k]} for p,k in [('project.godot','project'),('main.tscn','scene'),('main.gd','script'),('export_presets.cfg','preset')]]
def call(name,wid,values,onerror=None):
    out={'id':name,'name':name,'type':'n8n-nodes-base.executeWorkflow','typeVersion':1.4,'position':[0,0],
        'parameters':{'source':'database','mode':'once','workflowId':{'__rl':True,'mode':'id','value':wid},
            'workflowInputs':{'mappingMode':'defineBelow','value':values,'schema':[{'id':k,'displayName':k,'type':'string','display':True,'required':False} for k in values]},'options':{'waitForSubWorkflow':True}}}
    if onerror:out['onError']=onerror
    return out
cred={'httpHeaderAuth':{'id':'5MHOa2qv8V2zoGMA','name':'CONVERGENCE experimental executor'}}
nodes=[{'id':'start','name':'Authenticated Lab fixture','type':'n8n-nodes-base.webhook','typeVersion':2.1,'position':[0,0],
    'parameters':{'httpMethod':'POST','path':'convergence/capability-acceptance','authentication':'headerAuth','responseMode':'responseNode','options':{}},'credentials':cred},
    {'id':'claim','name':'Verify Lab delegation','type':'n8n-nodes-base.httpRequest','typeVersion':4.2,'position':[260,0],
     'parameters':{'method':'POST','url':'http://nova-convergence:8080/convergence/internal/capabilities/claim','authentication':'genericCredentialType','genericAuthType':'httpHeaderAuth','sendBody':True,'specifyBody':'json',
         'jsonBody':"={{ JSON.stringify({execution_id:$execution.id,delegation:$('Authenticated Lab fixture').first().json.body.nova_delegation}) }}",'options':{}},'credentials':cred},
    {'id':'wait','name':'Binding verification window','type':'n8n-nodes-base.wait','typeVersion':1.2,'position':[520,0],'parameters':{'resume':'timeInterval','amount':8,'unit':'seconds'}},
    call('Reject foreign project',state['runtime']['id'],{'payload':'{"action":"read","path":"main.gd","project_id":7}',
        'nova_delegation':"={{ $('Authenticated Lab fixture').first().json.body.nova_delegation }}"},'continueRegularOutput'),
    {'id':'assert','name':'Assert project override refused','type':'n8n-nodes-base.code','typeVersion':2,'position':[1040,0],
     'parameters':{'jsCode':"if (!$json.error) throw new Error('Cross-project override was not rejected'); return [{json:{rejected:true}}];"}},
    call('Apply actual Godot project','oJAjzmKJuqiF3aYN',{'files_json':json.dumps(files),'pass_label':'deterministic-acceptance',
        'nova_delegation':"={{ $('Authenticated Lab fixture').first().json.body.nova_delegation }}"}),
    {'id':'reply','name':'Actual runtime and browser evidence','type':'n8n-nodes-base.respondToWebhook','typeVersion':1.4,'position':[1560,0],
     'parameters':{'respondWith':'json','responseBody':'={{ $json }}','options':{}}}]
for i,n in enumerate(nodes):n['position']=[i*260,0]
w=api('POST','workflows',{'name':'CONVERGENCE · Deterministic delegated Godot acceptance','nodes':nodes,
    'connections':{nodes[i]['name']:{'main':[[{'node':nodes[i+1]['name'],'type':'main','index':0}]]} for i in range(len(nodes)-1)},
    'settings':{'executionOrder':'v1','saveExecutionProgress':True,'saveDataSuccessExecution':'all','saveDataErrorExecution':'all','executionTimeout':600}})
live=api('POST','workflows/'+w['id']+'/activate',{'versionId':w['versionId']})
fixture_policy={k:v for k,v in state['policy'].items() if k!='completion'}
row={'service_id':'test.godot-delegation','title':'Deterministic Godot acceptance','description':'Temporary integration test, no models or costs.',
    'workflow_id':w['id'],'live_version':live['activeVersionId'],'input_schema':json.dumps({'type':'object','properties':{'request':{'type':'string','title':'Test request'}},'required':['request'],'x-nova-runtime':fixture_policy}),'enabled':True,'approved':True}
api('POST','data-tables/'+private['service_table']+'/rows',{'data':[row]})
out={'workflow_id':w['id'],'version':live['activeVersionId'],'service_id':row['service_id']};receipt.write_text(json.dumps(out));receipt.chmod(0o600);print(json.dumps(out))
