"""Add read-only native discovery over existing capability authorization, no AI calls."""
import copy,json,sys,time
from pathlib import Path
sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api
root=Path('/opt/nova-convergence');file=root/'capability-discovery.json';private=json.loads((root/'private.json').read_text());stage=sys.argv[1]
if stage=='prepare':
    if file.exists():raise SystemExit('Discovery already prepared; preserve its pin')
    trigger={'id':'discover','name':'Read-only Lab context','type':'n8n-nodes-base.executeWorkflowTrigger','typeVersion':1.3,'position':[0,0],
        'parameters':{'inputSource':'workflowInputs','workflowInputs':{'values':[{'name':'lab_context','type':'string'}]}}}
    call={'id':'catalog','name':'Discover approved Lab services','type':'n8n-nodes-base.httpRequest','typeVersion':4.2,'position':[300,0],
        'parameters':{'method':'POST','url':'http://nova-convergence:8080/convergence/internal/capabilities/invoke','authentication':'genericCredentialType','genericAuthType':'httpHeaderAuth',
            'sendBody':True,'specifyBody':'json','jsonBody':"={{ JSON.stringify({execution_id:$execution.id,payload:{action:'list',lab_context:$json.lab_context}}) }}",'options':{'timeout':15000}},
        'credentials':{'httpHeaderAuth':{'id':'5MHOa2qv8V2zoGMA','name':'CONVERGENCE experimental executor'}}}
    w=api('POST','workflows',{'name':'NOVA · Discover approved services (read only)','nodes':[trigger,call],
        'connections':{trigger['name']:{'main':[[{'node':call['name'],'type':'main','index':0}]]}},
        'settings':{'executionOrder':'v1','saveExecutionProgress':True,'executionTimeout':30}})
    live=api('POST','workflows/'+w['id']+'/activate',{'versionId':w['versionId']})
    identity={'id':w['id'],'version':live['activeVersionId'],'read_only':True}
    file.write_text(json.dumps(identity));file.chmod(0o600)
    backup=root/'backups'/('discovery-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()));backup.mkdir(mode=0o700)
    (backup/'private-before.json').write_text(json.dumps(private));(backup/'private-before.json').chmod(0o600)
    private['capability_discovery']=identity;(root/'private.json').write_text(json.dumps(private));(root/'private.json').chmod(0o400)
    print(json.dumps(identity));raise SystemExit()
if stage!='publish':raise SystemExit('Expected prepare or publish')
identity=json.loads(file.read_text());agent=api('GET','agents/'+private['agent_id'])
if agent['versionId']!=agent['activeVersionId']:raise SystemExit('Unpublished owner agent edits exist; preserve them')
config=copy.deepcopy(agent['config'])
if any(t.get('name')=='nova_services' for t in config['tools']):raise SystemExit('Discovery tool already attached')
backup=root/'backups'/('discovery-agent-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()));backup.mkdir(mode=0o700)
(backup/'agent-before.json').write_text(json.dumps(agent));(backup/'agent-before.json').chmod(0o600)
config['tools'].append({'type':'workflow','workflowId':identity['id'],'workflow':'NOVA · Discover approved services (read only)','name':'nova_services','requireApproval':False,
    'description':'Read-only discovery of currently approved runtime-backed services in the active NOVA Lab context. Cannot invoke any service, execute code, create tasks or grant approval. Use before requesting a paid service invocation.',
    'inputs':{'lab_context':{'mode':'ai','description':'Copy runtime_context exactly from the original authenticated NOVA Lab envelope.'}}})
invoke=next(t for t in config['tools'] if t['name']=='nova_service')
if invoke['requireApproval'] is not True:raise SystemExit('Preserve paid native approval policy')
invoke['description']='Invoke a currently approved service after checking nova_services. Paid execution requires native approval and a pinned catalog release. If unavailable, stop and report the catalog/version blocker; repeated human approvals cannot register or approve a release. '+invoke['description']
invoke['inputs']['payload']['description']='Invocation JSON only: service_id, inputs, lab_context copied from the original NOVA envelope. Use nova_services for read-only discovery, not action:list on this paid approval tool.'
config['instructions']+='\n\n## Availability before service approval\nUse nova_services for read-only catalog discovery before requesting nova_service execution. Only invoke a service returned as currently approved. Discovery requires no execution approval and its server identity cannot invoke a service. If unavailable or release changed, report BLOCKED and stop; repeated CONVERGENCE approvals do not approve a catalog release. Do not retry approval or use nova_runtime as a substitute to launch an unavailable creative pipeline. Existing nova_runtime approval/security policies remain unchanged for legitimate independent operations. A valid paid service still requires native approval, bound to the exact approved release and inputs.\n'
assert {k:v for k,v in config.items() if k not in ('tools','instructions')}=={k:v for k,v in agent['config'].items() if k not in ('tools','instructions')}
out=api('PUT','agents/'+agent['id'],{'config':config,'baseConfigHash':agent['configHash']})
live=api('POST','agents/'+agent['id']+'/publish',{'versionId':out['versionId']});identity['agent_version']=live['activeVersionId'];file.write_text(json.dumps(identity,indent=2));print(json.dumps(identity))
