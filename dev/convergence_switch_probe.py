"""Real owner-authorized connection check; approve only the bounded fixture operations."""
import json
from pathlib import Path
import sys
import urllib.request
import uuid

root=Path('/opt/nova-convergence')
private=json.loads((root/'private.json').read_text())
state_file=root/'agent-switch-proof.json'
def call(path,body=None):
    req=urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/'+path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'X-Vellur-Admin':private['admin_secret'],'X-Vellur-Request':'1',
            'Idempotency-Key':'switch-proof-'+uuid.uuid4().hex,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)

mode=sys.argv[1]
if mode=='start':
    project=call('projects',{'name':'NOVA Experimental · connection check'})
    run=call('runs',{'project':project['id'],'message':
        'Test real minimal de conectare în acest proiect izolat: creează connection-proof.txt '
        'cu textul exact NOVA_EXPERIMENTAL_LAB_OK, apoi citește-l pentru confirmare. '
        'Folosește nova_runtime write și read, fără comenzi, rețea, cercetare sau alte fișiere. '
        'Nu este o cerere de preview web. Clasifică cererea o singură dată. '
        'Aprobările pentru aceste două operații de test vor fi furnizate de verificator. '
        'Răspunde concis, doar cu ce confirmă rezultatele efective.'})
    state_file.write_text(json.dumps({'project':project['id'],'run':run['id'],'expected_agent':private['agent_id']}))
    print(json.dumps({'project':project['id'],'run':run['id'],'agent_id':run['agent_id'],'state':run['state']}))
else:
    proof=json.loads(state_file.read_text())
    run=next(r for r in call('state')['runs'] if r['id']==proof['run'])
    summary={'run':run['id'],'project':run['project'],'agent_id':run['agent_id'],'version':run['version'],
        'state':run['state'],'text':run['result'].get('text',''),'approval_count':len(run['result'].get('approvals',[]))}
    if mode=='approve' and run['state']=='waiting_approval':
        approvals=run['result']['approvals'];assert len(approvals)==1
        approval=approvals[0];args=json.loads(approval['arguments'])
        payload=json.loads(args['payload']) if isinstance(args.get('payload'),str) else args.get('payload')
        assert payload and payload['action'] in ('write','read') and payload['path']=='connection-proof.txt', 'Unapproved operation refused'
        if payload['action']=='write':assert payload['content']=='NOVA_EXPERIMENTAL_LAB_OK', 'Unexpected fixture content'
        call('runs/'+run['id']+'/approval',{'id':approval['id'],'approved':True})
        summary['approved_operation']=payload['action']
    events=call('runs/'+run['id']+'/events')['events']
    summary['runtime_operations']=[e['data'].get('action') for e in events if e['kind']=='runtime']
    summary['errors']=[e['data'] for e in events if e['kind']=='failed']
    print(json.dumps(summary,ensure_ascii=True))
