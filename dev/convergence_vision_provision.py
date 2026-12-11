"""Grant a bounded VISION workflow identity; keep all secret material on the VPS."""
import copy
import hashlib
import json
from pathlib import Path
import secrets
import sys
import urllib.request

sys.path.insert(0,'/opt/nova-synapse')
from n8n_api import api
root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text())
receipt_file=root/'vision-identity.json'
if receipt_file.exists():raise SystemExit('VISION identity already exists; preserve instead of duplicating')

def owner(path,body=None):
    req=urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/'+path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'X-Vellur-Admin':private['admin_secret'],'X-Vellur-Request':'1','Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)

project=owner('projects',{'name':'PROJECT VISION'})
token=secrets.token_urlsafe(48)
credential=api('POST','credentials',{'name':'PROJECT VISION · scoped runtime identity','type':'httpHeaderAuth','data':{'name':'X-Convergence-Scope','value':token}})
nodes=[
    {'id':'vision-input','name':'Approved routine operation','type':'n8n-nodes-base.executeWorkflowTrigger','typeVersion':1.3,'position':[0,0],
     'parameters':{'inputSource':'workflowInputs','workflowInputs':{'values':[{'name':'payload','type':'string'}]}}},
    {'id':'vision-runtime','name':'Execute with revocable VISION identity','type':'n8n-nodes-base.httpRequest','typeVersion':4.2,'position':[320,0],
     'parameters':{'method':'POST','url':'http://nova-convergence:8080/convergence/internal/scoped-tool',
        'authentication':'genericCredentialType','genericAuthType':'httpHeaderAuth','sendBody':True,'specifyBody':'json',
        'jsonBody':'={{ JSON.stringify({execution_id: $execution.id, payload: $json.payload}) }}','options':{'timeout':150000}},
     'credentials':{'httpHeaderAuth':{'id':credential['id'],'name':credential['name']}}},
    {'id':'vision-docs','name':'PROJECT VISION access contract','type':'n8n-nodes-base.stickyNote','typeVersion':1,'position':[0,-300],
     'parameters':{'height':240,'width':650,'content':'## PROJECT VISION · preauthorized routine operations\nDedicated revocable identity, fixed project workspace, pinned wrapper version. No fabricated native identity.\n\nPayload JSON string: status, list, read(path), write(path,content,expected_sha256 for edits), godot_info, godot_import, godot_run, godot_export, verify.\n\nNo arbitrary command, delete, deployment, credential or infrastructure access. 120 calls/hour; bounded runtime and workspace. Routine calls require no per-operation approval. Existing nova_runtime approval policy is unchanged.\n\nDo not change this wrapper or its credential without updating the owner-approved version binding. Never copy credential values into prompts or outputs.'}},
]
workflow=api('POST','workflows',{'name':'PROJECT VISION · Scoped routine runtime','nodes':nodes,
    'connections':{nodes[0]['name']:{'main':[[{'node':nodes[1]['name'],'type':'main','index':0}]]}},
    'settings':{'executionOrder':'v1','saveExecutionProgress':True,'saveDataSuccessExecution':'all','saveDataErrorExecution':'all','executionTimeout':150}})
live=api('POST','workflows/'+workflow['id']+'/activate',{'versionId':workflow['versionId']})
grant=owner('runtime-scopes',{'id':'project-vision','project':project['id'],'secret_hash':hashlib.sha256(token.encode()).hexdigest(),
    'workflow_id':workflow['id'],'workflow_version':live['activeVersionId'],'agents':['GXHGwomKEuYbdZNG']})
receipt={'scope_id':'project-vision','project_id':project['id'],'workflow_id':workflow['id'],'workflow_version':live['activeVersionId'],
    'credential_id':credential['id'],'agent_id':'GXHGwomKEuYbdZNG','policy':grant['policy']}
receipt_file.write_text(json.dumps(receipt,indent=2));receipt_file.chmod(0o600)
# This is an additive tool grant, not removal of any existing native approval.
agent=api('GET','agents/'+receipt['agent_id']);before=root/'backups'/'vision-agent-before.json';before.write_text(json.dumps(agent));before.chmod(0o600)
config=copy.deepcopy(agent['config'])
if any(t.get('name')=='vision_runtime' for t in config.get('tools',[])):raise SystemExit('VISION tool already present; review instead of overwriting')
config['tools'].append({'type':'workflow','workflowId':workflow['id'],'workflow':workflow['name'],'name':'vision_runtime','requireApproval':False,
    'description':'Preauthorized bounded routine Godot development in PROJECT VISION only. No shell, deletion, host or production access. JSON payload: status,list,read(path),write(path,content,expected_sha256 for edits),godot_info,godot_import,godot_run,godot_export,verify. Real receipts include ok,project_id,operation_id. Available to standalone sessions without a NOVA task lease.'})
config['instructions']+='''

## PROJECT VISION preauthorized workspace
The owner granted vision_runtime a dedicated revocable service identity for the fixed
PROJECT VISION workspace. In standalone n8n/Assistant work on PROJECT VISION, use this
tool for the supported bounded routine operations without requesting per-operation
approval. It is not a general shell or infrastructure permission. Keep the existing
nova_runtime approvals for ordinary NOVA Lab requests and other projects; do not use
VISION as a fallback to bypass a rejection or write another project's files.
Use the status response for the actual project identifier; never invent one. New
files use write(path,content). Before editing an existing file, read it and pass its
sha256 as expected_sha256. Paths are relative, no hidden/control files or traversal.
Godot operations are fixed headless commands. Use Compatibility rendering and a Web
preset with variant/thread_support=false. Then godot_import, godot_run, godot_export
and verify. Inspect ok and exit_code: a tool response alone is not success. verify
returns actual browser facts and capability preview links. Shell commands, deletion,
credentials, package/network installation and deployment remain restricted.
'''
updated=api('PUT','agents/'+agent['id'],{'config':config,'baseConfigHash':agent['configHash']})
published=api('POST','agents/'+agent['id']+'/publish',{'versionId':updated['versionId']})
receipt['agent_version']=published['activeVersionId'];receipt_file.write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt))
