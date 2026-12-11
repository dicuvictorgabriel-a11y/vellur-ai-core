"""Real refusal and in-flight revocation checks; restores the acceptance fixture."""
import concurrent.futures
import json
from pathlib import Path
import time
import urllib.request
import urllib.error

root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text());identity=json.loads((root/'vision-identity.json').read_text())
evidence={}
def owner(path,body=None):
    req=urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/'+path,data=json.dumps(body).encode() if body is not None else None,
        headers={'X-Vellur-Admin':private['admin_secret'],'X-Vellur-Request':'1','Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
def invoke(payload):
    req=urllib.request.Request('http://127.0.0.1:5678/webhook/convergence/vision-runtime-check',data=json.dumps({'payload':payload}).encode(),
        headers={'X-Convergence-Key':private['tool_key'],'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            raw=r.read();return r.status,json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:return error.code,{}
def routine(payload):
    status,result=invoke(payload)
    assert status==200 and result.get('ok'), 'routine request failed'
    return result

for name,payload in [('no_shell',{'action':'command','argv':['id']}),('no_delete',{'action':'delete','path':'main.gd'}),
    ('no_traversal',{'action':'read','path':'../6/connection-proof.txt'}),('no_project_override',{'action':'read','path':'main.gd','project':6})]:
    status,_=invoke(payload);evidence[name]=status>=400
original=routine({'action':'read','path':'main.gd'})
source=original['content']
slow=source.replace('func _ready() -> void:\n','func _ready() -> void:\n    if DisplayServer.get_name() == "headless":\n        OS.delay_msec(15000)\n',1)
assert slow!=source
routine({'action':'write','path':'main.gd','content':slow,'expected_sha256':original['sha256']})
try:
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(invoke,{'action':'godot_run'})
        run=None
        for _ in range(60):
            active=[r for r in owner('state')['runs'] if r['agent_id']=='scope:project-vision' and r['state']=='running']
            if active:run=active[0];break
            time.sleep(.1)
        assert run,'No active scoped execution observed'
        time.sleep(1)
        start=time.monotonic();owner('runtime-scopes/project-vision/revoke',{})
        status,_=future.result(timeout=12)
        evidence['running_operation_revoked']=status>=400 and time.monotonic()-start<10
        stopped=next(r for r in owner('state')['runs'] if r['id']==run['id'])
        evidence['canonical_job_cancelled']=stopped['state']=='cancelled'
        evidence['revoked_key_refused']=invoke({'action':'status'})[0]>=400
finally:
    owner('runtime-scopes/project-vision/approve',{'workflow_version':identity['workflow_version']})
    current=routine({'action':'read','path':'main.gd'})
    routine({'action':'write','path':'main.gd','content':source,'expected_sha256':current['sha256']})
evidence['restored_fixture']=routine({'action':'read','path':'main.gd'})['content']==source
evidence['reauthorized_routine_access']=routine({'action':'status'})['scope']=='project-vision'
evidence['passed']=all(evidence.values())
(root/'vision-security-evidence.json').write_text(json.dumps(evidence,indent=2));print(json.dumps(evidence))
raise SystemExit(0 if evidence['passed'] else 1)
