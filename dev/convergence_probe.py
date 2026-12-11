"""Run on the VPS; actual native-agent acceptance probe, not a model stub.

Only approves explicitly inspected proof operations inside the new test project.
No arbitrary suggested command is approved by this driver.
"""
import json
from pathlib import Path
import sys
import urllib.request
import uuid

root = Path('/opt/nova-convergence')
private = json.loads((root / 'private.json').read_text())
state_file = root / 'proof-state.json'

def call(path, body=None):
    req = urllib.request.Request('http://127.0.0.1:3341/autopilot/api/convergence/' + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'X-Vellur-Admin': private['admin_secret'], 'X-Vellur-Request': '1',
                 'Idempotency-Key': 'proof-' + uuid.uuid4().hex, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: '+e.read().decode()[:400]) from None

if sys.argv[1] == 'start':
    project = call('projects', {'name': 'Native n8n · real execution proof'})
    run = call('runs', {'project': project['id'], 'message':
        'Creează index.html pentru o pagină mobilă simplă cu titlul CONVERGENCE_NATIVE_E2E, '
        'un buton cu textul Crește și un contor inițial 0 care crește la fiecare apăsare. '
        'Folosește CSS și JavaScript inline, fără dependențe sau rețea. '
        'Folosește tool-ul nova_runtime write pentru index.html, apoi citește fișierul cu read '
        'pentru a verifica rezultatul. Nu rula alte comenzi. Nu pretinde că ai testat browserul.'})
    state_file.write_text(json.dumps({'project': project['id'], 'run': run['id']}))
    print(json.dumps({'project': project['id'], 'run': run['id'], 'state': run['state']}))
else:
    proof = json.loads(state_file.read_text())
    state = call('state')
    run = next(r for r in state['runs'] if r['id'] == proof['run'])
    print(json.dumps({'state': run['state'], 'result': run['result']}, ensure_ascii=False))
    if sys.argv[1] == 'approve' and run['state'] == 'waiting_approval':
        approvals = run['result']['approvals']
        assert len(approvals) == 1
        approval = approvals[0]
        args = json.loads(approval['arguments'])
        payload = json.loads(args['payload'])
        assert payload['action'] in ('write', 'read') and payload['path'] == 'index.html'
        if payload['action'] == 'write':
            assert 'CONVERGENCE_NATIVE_E2E' in payload['content'] and len(payload['content']) < 16000
        result = call('runs/' + run['id'] + '/approval', {'id': approval['id'], 'approved': True})
        print(json.dumps({'proof_operation_approved': payload['action'], 'response': result}))
