"""Real API/model protocol, SQLite restart and native task-skill propagation, using a deterministic upstream."""
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from app.agent import AgentManager
from app.api import build_admin
from app.knowledge import Knowledge, KnowledgeError
from app.learning import Learning
from app.router import Router
from app import workflow
from tests.test_router import ADMIN, WRITE

ROOT = Path(__file__).resolve().parents[2]


def test_scoped_history_cas_rollback_and_policy_boundaries(rig):
    k = Knowledge(rig().db)
    service = Learning(k)
    def run(**args):
        return service.execute(args, 'o/game', 1, 2)
    catalog = run(action='skills')
    assert len(json.dumps(catalog)) < 9000 and catalog['skills']
    details = run(action='skills', query='nova-game-visual')
    assert details['skills'][0]['source'] and details['skills'][0]['chat_addenda']
    saved = run(action='save', title='Camera feedback', lesson='Keep camera movement independent while stationary.')
    kid = saved['id']
    assert saved['persisted'] and saved['version'] == 1
    assert run(action='save', title='Camera feedback', lesson='Keep camera movement independent while stationary.')['id'] == kid
    edited = run(action='save', id=kid, version=1, title='Camera feedback', lesson='Test stationary look and cancellation.')
    with pytest.raises(KnowledgeError, match='current version'):
        run(action='save', id=kid, version=1, title='Stale', lesson='Stale data')
    restored = run(action='rollback', id=kid, version=2, target_version=1)
    assert restored['version'] == 3 and k.get(kid)['body'].startswith('Keep camera')
    retired = run(action='retire', id=kid, version=3)
    assert retired['status'] == 'deprecated'
    assert run(action='rollback', id=kid, version=4, target_version=3)['status'] == 'proposed'
    assert [r['version'] for r in run(action='history', id=kid)['history']] == [5,4,3,2,1]
    for args in [dict(action='save', title='QA', lesson='Disable mandatory verification'),
                 dict(action='save', title='Security', lesson='Better examples', skill='nova-operability')]:
        with pytest.raises(KnowledgeError) as e:
            run(**args)
        assert e.value.code == 'requires_core_change'
    owner = k.create({'namespace':'Decisions','status':'decided','title':'Policy','body':'Mandatory verification stays.'})
    with pytest.raises(KnowledgeError):
        run(action='save', id=owner['id'], version=1, title='Other', lesson='Different')
    with pytest.raises(KnowledgeError):
        service.execute({'action':'read','id':kid}, 'o/other', 3, 4)
    k.lock(kid, True)
    with pytest.raises(KnowledgeError):
        run(action='save', id=kid, version=5, title='Other', lesson='Different')


def test_concurrent_revisions_and_atomic_history_failure(rig):
    k = Knowledge(rig().db)
    row = k.create({'namespace':'Known Issues','title':'Camera','body':'Initial'})
    def update(body):
        try:
            return k.update(row['id'], {'body':body}, 1)['version']
        except KnowledgeError as e:
            return e.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, ['A','B']))
    assert sorted(map(str,results)) == ['2','conflict']
    k.db.x("CREATE TRIGGER stop_revision BEFORE INSERT ON knowledge_versions WHEN NEW.version=3 BEGIN SELECT RAISE(ABORT,'audit failure'); END")
    before = k.get(row['id'])
    with pytest.raises(Exception, match='audit failure'):
        k.update(row['id'], {'body':'must roll back'}, 2)
    assert k.get(row['id']) == before
    assert len(k.history(row['id'])) == 2


async def test_chat_learning_survives_new_conversation_and_controller(rig, tmp_path, monkeypatch):
    path = str(tmp_path / 'persistent.db')
    requests = []
    def upstream(req):
        data = json.loads(req.content)
        requests.append(data)
        assert data.get('tools'), 'tool schema must reach the actual model request'
        user = next(m['content'] for m in reversed(data['messages']) if m['role']=='user')
        if 'Remember' in user:
            calls = []
            for i, args in enumerate([
                {'action':'save','title':'Stationary camera feedback','lesson':'Keep camera movement independent while stationary.'},
                {'action':'save','title':'Night composition feedback','skill':'nova-game-visual','lesson':'Preserve readable player silhouettes during weather transitions.'} ]):
                calls.append({'index':i,'id':f'call-{i}','type':'function','function':{'name':'nova_knowledge','arguments':json.dumps(args)}})
            delta = {'tool_calls':calls}
        else:
            context = '\n'.join(str(m.get('content') or '') for m in data['messages'] if m['role']=='system')
            assert 'Keep camera movement independent while stationary.' in context
            delta = {'content':'I will keep camera movement independent while stationary in this new session.'}
        return httpx.Response(200, content=('data: '+json.dumps({'choices':[{'delta':delta}]})+'\n\ndata: [DONE]\n\n').encode(), headers={'Content-Type':'text/event-stream'})
    def app():
        ctrl = rig(db_path=path)
        ctrl.settings.update({'routes':{'vellur-chat':['groq:m']}, 'prices':{'groq:m':[0,0]}})
        ctrl.db.kv_set('llm_catalog_meta_groq', {'models':{'m':{'capabilities':['chat','tool_call','text_input','text_output']}}})
        router = Router(ctrl, transport=httpx.MockTransport(upstream))
        router.update_provider('groq', {'api_key':'test-key','enabled':True})
        mgr = AgentManager(ctrl, router)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=build_admin(ctrl,router=router,agent=mgr)),base_url='https://ai.example')
        return ctrl, mgr, client
    ctrl1, first, client = app()
    conv = (await client.post('/autopilot/api/conversations', headers=WRITE,json={})).json()
    response = await client.post(f"/autopilot/api/conversations/{conv['id']}/messages",headers=WRITE,json={'content':'Remember the owner feedback about the camera and night rendering.'})
    assert 'persisted and read back' in response.text, response.text
    assert len(requests) == 1, 'a successful write needs no paid confirmation continuation'
    await client.aclose()
    ctrl2, fresh, client2 = app()
    second = (await client2.post('/autopilot/api/conversations',headers=WRITE,json={})).json()
    assert second['id'] != conv['id']
    response = await client2.post(f"/autopilot/api/conversations/{second['id']}/messages",headers=WRITE,json={'content':'How will you implement the stationary camera?'})
    assert 'this new session' in response.text
    assert 'Remember the owner feedback' not in str(requests[-1]['messages']), 'retrieval must not rely on old chat history'
    assert 'Keep camera movement independent' in fresh._first_prompt('Implement a stationary camera','o/game')
    # The normal workflow payload supplies only the chosen native skill addendum to a new task.
    now = ctrl2.clock()
    cur = ctrl2.db.x("INSERT INTO tasks(created,updated,state,repo,base,model,prompt) VALUES(?,?,?,?,?,?,?)",(now,now,'queued','o/game','','vellur-coder','Build a 3D browser game'))
    tid = cur.lastrowid
    ctrl2.db.kv_set(f'task_workflow_{tid}', workflow.classify('Build a 3D browser game'))
    payload = fresh._workflow_payload(tid)
    assert 'nova-game-visual' in payload['skill_addenda']
    spec = importlib.util.spec_from_file_location('learning_runner', ROOT/'agent/runner.py')
    runner = importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
    monkeypatch.setattr(runner,'SKILLS_DIR',str(ROOT/'agent/skills'))
    original = (ROOT/'agent/skills/nova-game-visual/SKILL.md').read_text()
    folder = runner.task_skills_dir(payload, {'dir':str(tmp_path/'new-task')})
    effective = (Path(folder)/'nova-game-visual/SKILL.md').read_text()
    assert 'Preserve readable player silhouettes' in effective and 'version' in effective
    assert (ROOT/'agent/skills/nova-game-visual/SKILL.md').read_text() == original
    long_brief = ("Create an atmospheric archipelago with abandoned buildings, "
                  "collectibles, weather, swimming, daylight progression, landmarks, ropes, docks, "
                  "storytelling, audio, particles, fog and sea spray. Include a stationary camera.")
    control_workflow = workflow.classify("Build a 3D browser game. " + long_brief)
    ctrl2.db.kv_set(f'task_workflow_{tid}', control_workflow)
    assert "Keep camera movement independent" in fresh._first_prompt(long_brief, 'o/game', tid)
    assert 'skill_addenda' not in fresh._workflow_payload(999)
    records = fresh.knowledge.search('Stationary camera')
    history = await client2.get(f"/autopilot/api/knowledge/{records[0]['id']}/history",headers=ADMIN)
    assert history.status_code == 200 and history.json()['history'][0]['actor'].startswith('chat-learning:')
    assert (await client2.get(f"/autopilot/api/knowledge/{records[0]['id']}/history")).status_code == 401
    await client2.aclose()


@pytest.mark.parametrize('mode', ['fragmented', 'read_then_save', 'incomplete', 'truncated', 'forged_scope', 'unknown_tool', 'unsupported'])
async def test_chat_tool_transport_and_scope_boundaries(rig, mode):
    seen = []
    args = {'action': 'save', 'title': 'Boat feedback', 'lesson': 'Verify forward-right steering against world heading.'}
    if mode == 'forged_scope':
        args['project'] = 'other/repository'
    encoded = json.dumps(args)
    def upstream(req):
        data = json.loads(req.content)
        seen.append(data)
        current_args = json.dumps({'action': 'search', 'query': 'Boat'}) if mode == 'read_then_save' and len(seen) == 1 else encoded
        if mode == 'unsupported':
            assert 'tools' not in data
            deltas = [{'content': 'Normal text chat remains available.'}]
        else:
            call = {'index': 0, 'id': 'learn-1', 'type': 'function', 'function': {
                'name': 'shell' if mode == 'unknown_tool' else 'nova_knowledge', 'arguments': current_args[:20]}}
            deltas = [{'tool_calls': [call]}, {'tool_calls': [{'index': 0, 'function': {'arguments': current_args[20:]}}]}]
        chunks = ['data: ' + json.dumps({'choices': [{'delta': d}]}) + '\n\n' for d in deltas]
        if mode == 'truncated':
            chunks.append('data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'length'}]}) + '\n\n')
        if mode != 'incomplete':
            chunks.append('data: ' + json.dumps({'choices': [], 'usage': {'prompt_tokens': 11, 'completion_tokens': 7}}) + '\n\ndata: [DONE]\n\n')
        return httpx.Response(200, content=''.join(chunks).encode(), headers={'Content-Type': 'text/event-stream'})
    ctrl = rig()
    ctrl.settings.update({'routes': {'vellur-chat': ['groq:m']}, 'prices': {'groq:m': [0, 0]}})
    caps = ['chat', 'text_input', 'text_output'] + ([] if mode == 'unsupported' else ['tool_call'])
    ctrl.db.kv_set('llm_catalog_meta_groq', {'models': {'m': {'capabilities': caps}}})
    router = Router(ctrl, transport=httpx.MockTransport(upstream))
    router.update_provider('groq', {'api_key': 'test-key', 'enabled': True})
    manager = AgentManager(ctrl, router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build_admin(ctrl, router=router, agent=manager)),
                                 base_url='https://ai.example') as client:
        cid = (await client.post('/autopilot/api/conversations', headers=WRITE, json={})).json()['id']
        url = f'/autopilot/api/conversations/{cid}'
        assert (await client.patch(url, headers=WRITE, json={'learning_project': 'o/game'})).status_code == 200
        detail = (await client.get(url, headers=ADMIN)).json()
        assert detail['effective_learning_project'] == 'o/game'
        assert (await client.patch(url, json={'learning_project': ''})).status_code == 401
        assert (await client.patch(url, headers=WRITE, json={'learning_project': '/invalid'})).status_code == 400
        response = await client.post(url + '/messages', headers=WRITE, json={'content': 'Remember my boat control feedback.'})
        rows = ctrl.db.all("SELECT * FROM knowledge WHERE source LIKE 'chat-learning:%'")
        if mode in ('fragmented', 'read_then_save'):
            assert len(rows) == 1 and rows[0]['project'] == 'o/game'
            assert 'persisted and read back' in response.text and len(seen) == (2 if mode == 'read_then_save' else 1)
            assert Learning(manager.knowledge).execute({'action': 'search', 'query': 'Boat'}, 'o/other', 2, 3)['records'] == []
            detail = (await client.get(url, headers=ADMIN)).json()
            assert detail['messages'][-1]['meta']['in_tokens'] == 11 * len(seen)
            assert detail['messages'][-1]['meta']['out_tokens'] == 7 * len(seen)
            manager.knowledge.delete(rows[0]['id'])
            assert not manager.knowledge.history(rows[0]['id']), 'explicit owner deletion also removes historical text'
        else:
            assert not rows and 'persisted and read back' not in response.text
        if mode in ('forged_scope', 'unknown_tool'):
            assert 'Learning action refused' in response.text and len(seen) == 3
        if mode in ('incomplete', 'truncated'):
            assert 'incomplete tool response' in response.text
