"""Run inside the experimental controller; print facts only, never private settings."""
import asyncio
import json
from pathlib import Path
import time

import httpx


async def main():
    settings = json.loads(Path('/run/private.json').read_text())
    transport = httpx.AsyncHTTPTransport(uds=settings['worker_socket'])
    evidence = {'schema': 1, 'checked_at': time.time(), 'checks': {}}
    async with httpx.AsyncClient(transport=transport, timeout=150) as client:
        response = await client.get('http://executor/healthz')
        response.raise_for_status()
        evidence['checks']['socket_health'] = response.json().get('ok') is True

        async def operate(body):
            response = await client.post('http://executor/operate', json=body,
                headers={'X-Convergence-Key': settings['tool_key']})
            response.raise_for_status()
            return response.json()

        # Reserved acceptance-only projects; no production volume or files.
        project = 99001
        await operate({'project': project + 1, 'run': 'acceptance-peer', 'action': 'write',
            'path': 'private.txt', 'content': 'isolated acceptance fixture'})
        checks = '''import json,os,socket
result={"uid":os.getuid(),"root_secret_readable":os.access('/run/secrets/tool_key',os.R_OK),
"controller_socket_readable":os.access('/run/executor/api.sock',os.R_OK),
"peer_readable":os.access('/work/99002/private.txt',os.R_OK),
"docker_socket_exists":os.path.exists('/var/run/docker.sock')}
try:
 s=socket.create_connection(('1.1.1.1',443),timeout=2);s.close();result['egress_blocked']=False
except OSError:result['egress_blocked']=True
print(json.dumps(result))'''
        result = await operate({'project': project, 'run': 'runtime-acceptance',
            'action': 'command', 'argv': ['python3', '-c', checks], 'timeout': 10})
        assert result['exit_code'] == 0, 'isolation command failed'
        facts = json.loads(result['output'])
        evidence['checks'].update({
            'project_uid': facts['uid'] == 100000 + project,
            'no_root_secret': not facts['root_secret_readable'],
            'no_controller_socket': not facts['controller_socket_readable'],
            'no_peer_project': not facts['peer_readable'],
            'no_docker_socket': not facts['docker_socket_exists'],
            'no_egress': facts['egress_blocked'],
        })
        before = await operate({'project': 1, 'run': 'proof-reverify', 'action': 'fingerprint'})
        verification = await operate({'project': 1, 'run': 'proof-reverify', 'action': 'verify'})
        after = await operate({'project': 1, 'run': 'proof-reverify', 'action': 'fingerprint'})
        evidence['checks']['independent_browser'] = verification.get('verified') is True
        evidence['checks']['unchanged_source'] = before['fingerprint'] == after['fingerprint']
        evidence['verification'] = {k: v for k, v in verification.items() if k != 'screenshot_base64'}
    evidence['passed'] = all(evidence['checks'].values())
    print(json.dumps(evidence))
    raise SystemExit(0 if evidence['passed'] else 1)


asyncio.run(main())
