"""Live acceptance for isolated agent workspaces, run inside the controller container.

Real: the controller code, the live database, the executor (files, per-project uid,
commands, browser gate) and preview grants. Substituted: only the first step of
ScopedRuntime.identity, the credential + n8n execution lookup, because the key is
held encrypted by n8n and a native agent turn would be a paid model call. The agent
allowlist, enable/expiry and everything after identity run unchanged.

  docker exec -i nova-convergence-controller-1 python - phase1|phase2 < this file
"""
import asyncio
import hashlib
import json
import sys
import time

from fastapi import HTTPException

sys.path.insert(0, '/app')
from app.convergence import Convergence  # noqa: E402
from app.convergence_scopes import ScopedRuntime  # noqa: E402
from app.db import DB  # noqa: E402

LEGACY = 'ZBiIe4mkf28cGAAC'      # NOVA Legacy Native
EXPERIMENTAL = 'GXHGwomKEuYbdZNG'  # NOVA Experimental (existing VISION agent)
UNAPPROVED = 'KJOIaDL7sH3FFPsl'   # GODOT MOBILE STUDIO, never granted
NAME = 'nova-e2e'
STATE = '/data/verification/workspaces-e2e-state.json'

INDEX = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ORBIT probe</title><style>html,body{margin:0;height:100%;background:#0d0f12;color:#e8e6e1;font:14px system-ui}canvas{display:block;width:100%;height:80%}p{padding:12px}</style></head>
<body><canvas id="c"></canvas><p id="s">booting</p><script type="module" src="sim.js"></script></body></html>
"""
SIM = """import { step, colony } from './colony.js';
const canvas = document.getElementById('c'), ctx = canvas.getContext('2d'), status = document.getElementById('s');
let world = colony(24, 7);
function frame() {
  canvas.width = canvas.clientWidth; canvas.height = canvas.clientHeight;
  world = step(world);
  ctx.fillStyle = '#0d0f12'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  for (const e of world.entities) { ctx.fillStyle = `hsl(${e.id * 15},60%,${30 + e.energy / 2}%)`; ctx.beginPath(); ctx.arc(e.x * canvas.width, e.y * canvas.height, 4, 0, 7); ctx.fill(); }
  status.textContent = `tick ${world.tick} · ${world.entities.length} entities`;
  requestAnimationFrame(frame);
}
frame();
canvas.addEventListener('pointerdown', () => { world = { ...world, entities: world.entities.map((e) => ({ ...e, energy: 100 })) }; });
"""
COLONY = """export function colony(count, seed) {
  let s = seed; const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  return { tick: 0, entities: Array.from({ length: count }, (_, id) => ({ id, x: rnd(), y: rnd(), energy: 50 + Math.floor(rnd() * 50) })) };
}
export function step(world) {
  return { tick: world.tick + 1, entities: world.entities.map((e) => ({ ...e, x: (e.x + 0.002 * Math.cos(e.id + world.tick / 30) + 1) % 1, y: (e.y + 0.002 * Math.sin(e.id + world.tick / 40) + 1) % 1, energy: Math.max(0, e.energy - 0.05) })) };
}
"""
TEST = """import test from 'node:test';
import assert from 'node:assert/strict';
import { colony, step } from './colony.js';
test('colony is deterministic', () => { assert.deepEqual(colony(5, 7), colony(5, 7)); });
test('step advances time and drains energy', () => { const w = step(colony(3, 1)); assert.equal(w.tick, 1); assert.ok(w.entities.every((e) => e.energy < 100)); });
"""
PACKAGE = json.dumps({'name': 'orbit-probe', 'private': True, 'type': 'module', 'scripts': {'test': 'node --test'}})


def checker(results):
    def check(name, ok, evidence=None):
        results.append({'check': name, 'ok': bool(ok), **({'evidence': evidence} if evidence is not None else {})})
        print(('PASS ' if ok else 'FAIL ') + name + ('' if evidence is None else ' · ' + json.dumps(evidence)[:300]))
    return check


async def main(phase):
    private = json.load(open('/run/private.json'))
    service = Convergence(DB(private.get('db_path', '/data/autopilot.db')), private)
    scopes = ScopedRuntime(service)
    service.scopes = scopes
    counter = [int(time.time() * 1000)]

    async def identity(self, key, body):
        # Production identity after the credential/n8n lookup, verbatim in effect.
        scope = self.db.one('SELECT * FROM cv_runtime_scopes WHERE id=?', ('project-vision',))
        if not scope['enabled'] or scope['expires'] <= time.time():
            raise HTTPException(403, 'runtime scope revoked or expired')
        parent = body['parent']
        if parent.get('agentId') and parent['agentId'] not in json.loads(scope['agents']):
            raise HTTPException(403, 'native agent is outside this scope')
        return scope, body['execution_id'], parent
    ScopedRuntime.identity = identity

    async def call(agent, payload):
        counter[0] += 1
        parent = {'agentId': agent, 'threadId': 'e2e-thread-' + agent, 'runId': 'e2e', 'toolCallId': 'e2e-' + str(counter[0]), 'integrationType': 'n8n_chat'} if agent else {}
        return await scopes.tool('', {'execution_id': 'e2e' + str(counter[0]), 'payload': json.dumps(payload), 'parent': parent})

    async def refused(agent, payload):
        try:
            await call(agent, payload)
        except HTTPException as error:
            return error.status_code, error.detail
        return None, None

    results = []
    check = checker(results)
    try:
        if phase == 'phase1':
            status = await call(LEGACY, {'action': 'status'})
            check('NOVA Legacy Native is authorized and gets its own main workspace', status['workspace'] == 'main' and status['project_id'] != 7,
                  {'project_id': status['project_id'], 'operations': status['allowed_operations']})
            created = await call(LEGACY, {'action': 'project_create', 'project': NAME})
            check('project_create provisions an isolated workspace', created['project_id'] not in (7, status['project_id']), created)
            files = {'index.html': INDEX, 'sim.js': SIM, 'colony.js': COLONY, 'colony.test.js': TEST, 'package.json': PACKAGE}
            hashes = {}
            for path, content in files.items():
                w = await call(LEGACY, {'action': 'write', 'project': NAME, 'path': path, 'content': content})
                hashes[path] = w['sha256']
                if w['sha256'] != hashlib.sha256(content.encode()).hexdigest():
                    raise AssertionError('hash mismatch for ' + path)
            nested = await call(LEGACY, {'action': 'write', 'project': NAME, 'path': 'docs/notes/plan.md', 'content': '# ORBIT probe\n'})
            check('files and nested folders are written without manual directories', nested['ok'] and len(hashes) == 5, {'files': sorted(hashes) + ['docs/notes/plan.md']})
            back = await call(LEGACY, {'action': 'read', 'project': NAME, 'path': 'colony.js'})
            check('readback matches the written hash', back['sha256'] == hashes['colony.js'], {'sha256': back['sha256']})
            node = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['node', '--test'], 'timeout': 60})
            check('node --test runs in the workspace', node['ok'] and node['exit_code'] == 0 and 'pass 2' in node['output'], {'exit_code': node['exit_code'], 'tail': node['output'][-160:]})
            npm = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['npm', 'test'], 'timeout': 90})
            check('npm test runs the project script', npm['ok'] and npm['exit_code'] == 0, {'exit_code': npm['exit_code'], 'tail': npm['output'][-160:]})
            uid = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['node', '-e', 'console.log(process.getuid(), process.cwd())'], 'timeout': 20})
            check('commands run as the workspace uid inside the workspace', uid['output'].split()[0] == str(100000 + created['project_id']), {'output': uid['output'].strip()})
            net = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['node', '-e', "fetch('https://example.com').then(()=>console.log('online'),()=>console.log('offline'))"], 'timeout': 20})
            check('commands have no network egress', 'offline' in net['output'], {'output': net['output'].strip()[-80:]})
            peek = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['node', '-e', "try{require('fs').readdirSync('/work/7');console.log('READ')}catch(e){console.log(e.code)}"], 'timeout': 20})
            check('a workspace process cannot read another project directory', 'EACCES' in peek['output'], {'output': peek['output'].strip()})
            verify = await call(LEGACY, {'action': 'verify', 'project': NAME})
            check('browser gate verifies the app and issues a preview', verify['ok'] and verify.get('preview_url'), {'verified': verify.get('verification', {}).get('verified'), 'preview': (verify.get('preview_url') or '')[:52] + '…'})
            for argv in (['sh', '-c', 'id'], ['npm', 'install', 'left-pad'], ['npx', 'vite'], ['node', '/etc/passwd'], ['python3', '../x.py']):
                code, detail = await refused(LEGACY, {'action': 'run', 'project': NAME, 'argv': argv})
                check('refused: run ' + ' '.join(argv), code in (400, 403), {'status': code, 'detail': detail})
            json.dump({'project_id': created['project_id'], 'main': status['project_id'], 'hashes': hashes, 'preview_url': verify.get('preview_url')}, open(STATE, 'w'))
        else:
            saved = json.load(open(STATE))
            listed = await call(LEGACY, {'action': 'projects'})
            names = {w['name']: w['project_id'] for w in listed['workspaces']}
            check('workspaces persist across a controller and executor restart', names.get(NAME) == saved['project_id'] and names.get('main') == saved['main'], listed)
            for path, sha in saved['hashes'].items():
                again = await call(LEGACY, {'action': 'read', 'project': NAME, 'path': path})
                if again['sha256'] != sha:
                    raise AssertionError('changed after restart: ' + path)
            check('every file reads back with the same hash after restart', True, {'files': len(saved['hashes'])})
            rerun = await call(LEGACY, {'action': 'run', 'project': NAME, 'argv': ['node', '--test'], 'timeout': 60})
            check('tests still pass after restart', rerun['ok'], {'exit_code': rerun['exit_code']})
            code, detail = await refused(EXPERIMENTAL, {'action': 'read', 'project': NAME, 'path': 'colony.js'})
            check('another approved agent cannot reach this workspace by name', code == 404, {'status': code, 'detail': detail})
            listing = await call(EXPERIMENTAL, {'action': 'list'})
            check('NOVA Experimental keeps project 7 as its main workspace, without Legacy files', listing['project_id'] == 7 and 'colony.js' not in listing.get('files', []), {'project_id': listing['project_id']})
            for payload, name in (({'action': 'list', 'project': 7}, 'numeric project id'), ({'action': 'list', 'project': str(saved['project_id'])}, 'project id as text'),
                                  ({'action': 'read', 'project': NAME, 'path': '../7/project.godot'}, 'path traversal'), ({'action': 'list', 'project': '../main'}, 'workspace traversal')):
                code, detail = await refused(LEGACY, payload)
                check('refused: ' + name, code in (400, 403, 404), {'status': code, 'detail': detail})
            code, detail = await refused(UNAPPROVED, {'action': 'status'})
            check('an agent the owner never granted stays refused', code == 403 and detail == 'native agent is outside this scope', {'status': code, 'detail': detail})
            code, detail = await refused(None, {'action': 'list', 'project': NAME})
            check('the workflow service principal cannot address agent workspaces', code == 403, {'status': code, 'detail': detail})
            print('PREVIEW ' + (saved.get('preview_url') or ''))
    finally:
        await service.close()
    failed = [r for r in results if not r['ok']]
    print(json.dumps({'phase': phase, 'passed': len(results) - len(failed), 'failed': len(failed)}))
    raise SystemExit(1 if failed else 0)


asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else 'phase1'))
