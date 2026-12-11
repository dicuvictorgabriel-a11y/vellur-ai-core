"""Server-only provisioning of NEW experimental n8n artifacts. Prints IDs, never secrets.

Run with the existing root-only n8n API helper. Existing owner drafts are read,
not overwritten. All references and private material stay outside Git.
"""
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import re

sys.path.insert(0, '/opt/nova-synapse')
from n8n_api import api as _api

def api(method, path, body=None):
    try:
        return _api(method, path, body)
    except Exception as e:
        status = re.search(r'HTTP (\d+)', str(e))
        raise RuntimeError(f'n8n {method} {path}: HTTP {status[1] if status else "transport error"}') from None

ROOT = Path('/opt/nova-convergence')
ROOT.mkdir(mode=0o700, exist_ok=True)
private_path = ROOT / 'private.json'
if private_path.exists():
    raise SystemExit('Provisioning already exists; refusing to duplicate or overwrite artifacts')
tool_key, channel_key = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
pending = ROOT / 'provision-private.json'
pending.write_text(json.dumps({'tool_key': tool_key, 'channel_key': channel_key}))
pending.chmod(0o600)
credential = api('POST', 'credentials', {'name': 'CONVERGENCE experimental executor', 'type': 'httpHeaderAuth',
    'data': {'name': 'X-Convergence-Key', 'value': tool_key}})
channel = api('POST', 'credentials', {'name': 'CONVERGENCE experimental API channel', 'type': 'httpHeaderAuth',
    'data': {'name': 'X-Convergence-Channel', 'value': channel_key}})
nodes = [
    {'id': 'cv-runtime-input', 'name': 'Runtime operation', 'type': 'n8n-nodes-base.executeWorkflowTrigger', 'typeVersion': 1.3, 'position': [0, 0],
     'parameters': {'inputSource': 'workflowInputs', 'workflowInputs': {'values': [{'name': 'payload', 'type': 'string'}]}}},
    {'id': 'cv-runtime-http', 'name': 'Execute with verified native session scope', 'type': 'n8n-nodes-base.httpRequest', 'typeVersion': 4.2, 'position': [300, 0],
     'parameters': {'method': 'POST', 'url': 'http://nova-convergence:8080/convergence/internal/tool',
                    'authentication': 'genericCredentialType', 'genericAuthType': 'httpHeaderAuth', 'sendBody': True,
                    'specifyBody': 'json', 'jsonBody': '={{ JSON.stringify({execution_id: $execution.id, payload: $json.payload}) }}',
                    'options': {'timeout': 120000}},
     'credentials': {'httpHeaderAuth': {'id': credential['id'], 'name': credential['name']}}},
]
workflow = api('POST', 'workflows', {'name': 'CONVERGENCE · Scoped execution', 'nodes': nodes,
    'connections': {'Runtime operation': {'main': [[{'node': nodes[1]['name'], 'type': 'main', 'index': 0}]]}},
    'settings': {'executionOrder': 'v1', 'saveExecutionProgress': True, 'saveDataSuccessExecution': 'all',
                 'saveDataErrorExecution': 'all', 'executionTimeout': 150}})
api('POST', 'workflows/' + workflow['id'] + '/activate', {'versionId': workflow['versionId']})
config = {
    'name': 'NOVA Convergence', 'model': 'openrouter/deepseek/deepseek-v4.1-flash-1017', 'credential': 'onS4sn6Z5pF38TYb',
    'instructions': 'You are NOVA, the owner\'s developer. Speak Romanian. Use the secure NOVA runtime tool for actual files and commands. '
        'The tool takes a JSON string payload with action write (path,content), read (path), list, or command (argv array,timeout seconds). '
        'You have no host, Docker, production or credential access. Do not invent outputs or claim completion without real evidence. '
        'Use write to implement the requested files, then use read or command for verification. Every runtime call requires owner approval. '
        'Use relative paths, bounded commands, and concise replies. Do not commit, push or deploy. '
        'Use one reasoning loop; never start another coding agent. Preserve the owner request and verified project constraints.',
    'tools': [{'type': 'workflow', 'workflowId': workflow['id'], 'workflow': workflow['name'], 'name': 'nova_runtime',
               'description': 'Execute a real, project-scoped file or command operation. JSON payload actions: write,read,list,command. Approval required.',
               'requireApproval': True}],
    'memory': {'enabled': True, 'storage': 'n8n', 'observationalMemory': {'enabled': False}},
    'config': {'toolCallConcurrency': 1, 'maxIterations': 12, 'guardrails': {'budget': {'enabled': True, 'sessionCostCapUsd': 0.10}}},
    'integrations': [{'type': 'webhook', 'credentialId': channel['id'], 'settings': {'authentication': 'headerAuth'}},
                     {'type': 'n8n_chat', 'credentialId': ''}],
}
agent = api('POST', 'agents', {'name': config['name'], 'config': config})
published = api('POST', 'agents/' + agent['id'] + '/publish', {})
private = {'agent_id': agent['id'], 'n8n_url': 'http://nova-n8n-n8n-1:5678',
           'api_key': Path('/opt/nova-n8n/secrets/synapse_n8n_api_key').read_text().strip(),
           'tool_key': tool_key, 'channel_key': channel_key, 'worker_url': 'http://executor:7070',
           'tool_workflows': [workflow['id']], 'admin_secret': secrets.token_urlsafe(48)}
private_path.write_text(json.dumps(private))
os.chown(private_path, 10001, 10001)
os.chmod(private_path, 0o400)
key_path = ROOT / 'executor-key'
key_path.write_text(tool_key)
os.chmod(key_path, 0o400)
# Copy ONLY the owner's existing password verifier into a new isolated DB. No sessions,
# credentials, projects, settings, inference ledger or production task table are attached.
source = sqlite3.connect('file:/var/lib/docker/volumes/vellur-ai-core-autopilot-data/_data/autopilot.db?mode=ro', uri=True)
password = source.execute("SELECT value FROM kv WHERE key='admin_password'").fetchone()[0]
source.close()
(ROOT / 'password-verifier.json').write_text(password)
os.chown(ROOT / 'password-verifier.json', 10001, 10001)
os.chmod(ROOT / 'password-verifier.json', 0o400)
receipt = {'agent_id': agent['id'], 'agent_version': published.get('activeVersionId'), 'workflow_id': workflow['id'],
           'runtime_credential_id': credential['id'], 'channel_credential_id': channel['id']}
(ROOT / 'native-ids.json').write_text(json.dumps(receipt, indent=2))
print(json.dumps(receipt))
