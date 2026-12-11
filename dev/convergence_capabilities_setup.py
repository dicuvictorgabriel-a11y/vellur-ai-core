"""Server-only additive capability setup; no models, no project execution.

Stage 'prepare' creates reusable adapters and integrates Lab apply. 'publish'
guards/rewires only creative integration nodes, registers the pinned service and
adds a native agent tool using optimistic concurrency. Private backups stay VPS.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api
ROOT=Path('/opt/nova-convergence');STATE=ROOT/'capability-identity.json'
CREDENTIAL={'id':'5MHOa2qv8V2zoGMA','name':'CONVERGENCE experimental executor'}
PIPELINE='dAa0ZmXLaJKEe9CS';APPLY='oJAjzmKJuqiF3aYN'


def backup(name,value):
    folder=ROOT/'backups'/'reusable-capabilities';folder.mkdir(exist_ok=True,mode=0o700)
    path=folder/name
    if not path.exists():path.write_text(json.dumps(value));path.chmod(0o600)


def save(state):STATE.write_text(json.dumps(state,indent=2));STATE.chmod(0o600)


def http_node(name,suffix,body,pos):
    return {'id':name.lower().replace(' ','-'),'name':name,'type':'n8n-nodes-base.httpRequest','typeVersion':4.2,'position':pos,
        'parameters':{'method':'POST','url':'http://nova-convergence:8080/convergence/internal/capabilities/'+suffix,
            'authentication':'genericCredentialType','genericAuthType':'httpHeaderAuth','sendBody':True,'specifyBody':'json','jsonBody':body,'options':{'timeout':150000}},
        'credentials':{'httpHeaderAuth':CREDENTIAL}}


def create(name,suffix,fields,body):
    start={'id':'start','name':'Approved capability input','type':'n8n-nodes-base.executeWorkflowTrigger','typeVersion':1.3,'position':[0,0],
        'parameters':{'inputSource':'workflowInputs','workflowInputs':{'values':[{'name':f,'type':'string'} for f in fields]}}}
    call=http_node('Verified Lab service',suffix,body,[320,0])
    workflow=api('POST','workflows',{'name':name,'nodes':[start,call],'connections':{start['name']:{'main':[[{'node':call['name'],'type':'main','index':0}]]}},
        'settings':{'executionOrder':'v1','saveExecutionProgress':True,'executionTimeout':160,'saveDataSuccessExecution':'all','saveDataErrorExecution':'all'}})
    active=api('POST','workflows/'+workflow['id']+'/activate',{'versionId':workflow['versionId']})
    return {'id':workflow['id'],'version':active['activeVersionId']}


def update(w,nodes,connections):
    if w['versionId']!=w['activeVersionId']:raise RuntimeError('Unpublished owner edits exist; preserve them')
    current=api('GET','workflows/'+w['id'])
    if current['versionId']!=w['versionId']:raise RuntimeError('Concurrent workflow edit; stop')
    out=api('PUT','workflows/'+w['id'],{'name':w['name'],'nodes':nodes,'connections':connections,'settings':w['settings']})
    live=api('POST','workflows/'+w['id']+'/activate',{'versionId':out['versionId']})
    return live['activeVersionId']


def policy(state):return {'wrapper':state['runtime']['id'],'version':state['runtime']['version'],
    'operations':['status','list','read','write','godot_info','godot_import','godot_run','godot_export','verify'],
    'completion':{'field':'status','value':'COMPLETE'}}


stage=sys.argv[1]
if stage=='prepare':
    if STATE.exists():raise SystemExit('Adapters already prepared; preserve state')
    state={'runtime':create('NOVA · Delegated project runtime','runtime',['payload','nova_delegation'],
        '={{ JSON.stringify({execution_id:$execution.id,delegation:$json.nova_delegation,payload:$json.payload}) }}')}
    save(state)
    state['invoke']=create('NOVA · Invoke approved service','invoke',['payload'],
        '={{ JSON.stringify({execution_id:$execution.id,payload:$json.payload}) }}');save(state)
    w=api('GET','workflows/'+APPLY);backup('lab-apply-before.json',w);nodes=copy.deepcopy(w['nodes'])
    for n in nodes:
        if n['name']=='Prepare writes':
            code=n['parameters']['jsCode'].replace("if (!Array.isArray(list) && typeof ctx.files_json", "if ((!Array.isArray(list) || !list.length) && typeof ctx.files_json")
            n['parameters']['jsCode']=code
        if n['type']=='n8n-nodes-base.executeWorkflow':
            p=n['parameters'];p['workflowId']={'__rl':True,'mode':'id','value':"={{ $('Apply request').first().json.nova_delegation ? '"+state['runtime']['id']+"' : 'tWJo26x7UBt3brya' }}"}
            p['workflowInputs']['value']['nova_delegation']="={{ $('Apply request').first().json.nova_delegation || '' }}"
            p['workflowInputs']['schema'].append({'id':'nova_delegation','displayName':'nova_delegation','type':'string','required':False,'display':True})
    state['apply_version']=update(w,nodes,w['connections']);state['policy']=policy(state);save(state)
    private=json.loads((ROOT/'private.json').read_text());backup('private-before.json',private)
    private['capability_tool']=state['invoke'];(ROOT/'private.json').write_text(json.dumps(private));(ROOT/'private.json').chmod(0o400)
    print(json.dumps(state));raise SystemExit()

if stage!='publish':raise SystemExit('Expected prepare or publish')
state=json.loads(STATE.read_text())
if state.get('pipeline_version'):raise SystemExit('Already published; preserve current owner edits')
w=api('GET','workflows/'+PIPELINE);backup('creative-before.json',w)
if w['activeVersionId']!='8e1b77b7-4fd0-4101-931f-ece02dbb506b':raise RuntimeError('Creative pipeline changed; reconcile first')
nodes=copy.deepcopy(w['nodes']);connections=copy.deepcopy(w['connections'])
guard=http_node('Verify Lab delegation','claim',"={{ JSON.stringify({execution_id:$execution.id,delegation:$('Game request').first().json.body.nova_delegation}) }}",[160,-160])
nodes.append(guard);old=connections['Game request'];connections['Game request']={'main':[[{'node':guard['name'],'type':'main','index':0}]]};connections[guard['name']]=old
changed=[]
for n in nodes:
    if n['name']=='Pipeline settings':
        for field in n['parameters']['assignments']['assignments']:
            if field['name']=='project_root':field['value']="={{ 'lab://project-' + $('Verify Lab delegation').first().json.project_id }}"
            if field['name']=='lab_wrapper_workflow':field['value']=state['runtime']['id']
    if n['type']=='n8n-nodes-base.executeWorkflow':
        p=n['parameters']
        if n['name']=='Probe Godot runtime':p['workflowId']={'__rl':True,'mode':'id','value':state['runtime']['id']}
        p['workflowInputs']['value']['nova_delegation']="={{ $('Game request').first().json.body.nova_delegation }}"
        p['workflowInputs']['schema'].append({'id':'nova_delegation','displayName':'nova_delegation','type':'string','required':True,'display':True})
    before=next((x for x in w['nodes'] if x['id']==n['id']),None)
    if before!=n:changed.append(n['name'])
allowed={'Verify Lab delegation','Pipeline settings','Probe Godot runtime','Write project and import','Apply correction and recheck','Apply pass three and recheck'}
assert set(changed)<=allowed
state['preserved_nodes_sha256']=hashlib.sha256(json.dumps([n for n in nodes if n['name'] not in allowed],sort_keys=True).encode()).hexdigest()
state['integration_nodes_changed']=changed
state['pipeline_version']=update(w,nodes,connections);save(state)
private=json.loads((ROOT/'private.json').read_text())
schema={'type':'object','additionalProperties':False,'required':['request'],'properties':{
    'request':{'type':'string','title':'Game request','minLength':12,'maxLength':12000},
    'reference_image_url':{'type':'string','maxLength':2000},'project_slug':{'type':'string','maxLength':48},
    'max_usd':{'type':'number','minimum':0.01,'maximum':0.5}},'x-nova-runtime':state['policy']}
rows=api('GET','data-tables/'+private['service_table']+'/rows?limit=100')['data']
if any(r['service_id']=='godot.creative' for r in rows):raise RuntimeError('Service already registered; reconcile')
api('POST','data-tables/'+private['service_table']+'/rows',{'data':[{'service_id':'godot.creative','title':'GODOT Creative Pipeline','description':'Native creative pipeline, isolated in the current Lab project; asynchronous, independently verified.',
    'workflow_id':PIPELINE,'live_version':state['pipeline_version'],'input_schema':json.dumps(schema),'enabled':True,'approved':True}]})
agent=api('GET','agents/'+private['agent_id']);backup('agent-before.json',agent);config=copy.deepcopy(agent['config'])
if any(t.get('name')=='nova_service' for t in config.get('tools',[])):raise RuntimeError('Service tool already exists')
config['tools'].append({'type':'workflow','workflowId':state['invoke']['id'],'workflow':'NOVA · Invoke approved service','name':'nova_service','requireApproval':True,
    'description':'Invoke a catalog-approved service in the actual active NOVA Lab project. Discover services with action:list and the same Lab context. godot.creative accepts request, optional reference_image_url/project_slug/max_usd (max 0.5). No standalone workspace or invented project IDs. Returns asynchronous capability/parent IDs; completion and preview appear in Lab Activity. Never repeat a paid service while pending.',
    'inputs':{'payload':{'mode':'ai','description':'JSON string {"service_id":"godot.creative","inputs":{"request":"owner game request"},"lab_context":"copy runtime_context from original NOVA envelope"}. Do not add project/task IDs.'}}})
config['instructions']+='\n\n## Approved reusable Lab services\nFor a game creation request in any NOVA Lab project, use nova_service with service_id godot.creative and the original runtime_context as lab_context. This delegates the creative work to the published pipeline, not to a second agent loop. Native approval is required before invoking this paid capability. The backend binds the actual project and parent task. Never use vision_runtime for another project. Never invent or forward project IDs as authority. An accepted asynchronous receipt is pending work, not completion; Lab Activity and independent verification own the final status. Do not start a parallel implementation or repeatedly invoke a pending service.\n'
out=api('PUT','agents/'+agent['id'],{'config':config,'baseConfigHash':agent['configHash']})
live=api('POST','agents/'+agent['id']+'/publish',{'versionId':out['versionId']});state['agent_version']=live['activeVersionId'];state['service_id']='godot.creative';save(state)
print(json.dumps(state))
