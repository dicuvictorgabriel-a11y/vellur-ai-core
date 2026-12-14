"""Deterministic authorization and replay checks for explicit workflow service principals."""
import asyncio
import hashlib
import json

from fastapi import HTTPException
import httpx
import pytest

from app.convergence import Convergence
from app.convergence_scopes import MAX_WORKSPACES,ScopedRuntime,project_path
from app.db import DB

KEY='test-only-scope-key-'+40*'x'


@pytest.fixture
async def scoped(tmp_path):
    db=DB(str(tmp_path/'cv.db'));calls=[]
    # The fake executor keeps a file table: 'source.gd' exists, every other path
    # exists only once written (the controller reads before a write to decide
    # between create-only and compare-and-swap).
    files={'source.gd'}
    identity={'workflowId':'wrapper','workflowVersionId':'approved-v1','status':'running','data':{}}
    async def transport(req):
        if req.url.host=='n8n':
            if req.url.path.startswith('/api/v1/executions/'):return httpx.Response(200,json=identity)
            if req.url.path=='/api/v1/workflows/wrapper':return httpx.Response(200,json={'id':'wrapper','activeVersionId':'approved-v1'})
            if req.url.path=='/api/v1/agents/agent':return httpx.Response(200,json={'id':'agent','activeVersionId':'agent-v1'})
            raise AssertionError(str(req.url))
        body=json.loads(req.content);calls.append(body)
        if body['action']=='usage':result={'bytes':100,'files':2}
        elif body['action']=='fingerprint':result={'fingerprint':'fixed-source','files':{}}
        elif body['action']=='verify':result={'verified':True,'manifest':{'index.html':'sha'},'report':{'ok':True}}
        elif body['action']=='read' and body['path']=='export_presets.cfg':result={'content':'[preset.0]\nname="Web"\nplatform="Web"\n[preset.0.options]\nvariant/thread_support=false\n'}
        elif body['action']=='read' and body['path'] not in files:return httpx.Response(404,json={'detail':'not found'})
        else:result={'exit_code':0,'path':body.get('path'),'sha256':'a'*64,'content':'source'}
        if body['action']=='write':files.add(body['path'])
        return httpx.Response(200,json=result)
    s=Convergence(db,{'n8n_url':'http://n8n','worker_url':'http://worker','api_key':'test-api-key','tool_key':'test-tool-key','agent_id':'agent','tool_workflows':['legacy'],'public_origin':'https://lab.invalid','data_dir':str(tmp_path)},httpx.MockTransport(transport))
    db.x('INSERT INTO cv_projects VALUES(7,?,1)',('VISION',))
    scope=ScopedRuntime(s)
    await scope.create({'id':'project-vision','project':7,'secret_hash':hashlib.sha256(KEY.encode()).hexdigest(),'workflow_id':'wrapper','workflow_version':'approved-v1','agents':['agent']})
    yield scope,s,identity,calls
    await s.close()


def request(action='read',eid='1',**extra):return {'execution_id':eid,'payload':{'action':action,**({'path':'source.gd'} if action in ('read','write') else {}),**extra}}


@pytest.mark.asyncio
async def test_direct_workflow_principal_without_fabricated_native_identity(scoped):
    scope,s,_,calls=scoped
    result=await scope.tool(KEY,request())
    assert result['content']=='source' and calls[-1]['project']==7
    assert s.db.one('SELECT agent_id FROM cv_runs')['agent_id']=='scope:project-vision'


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'workflowId':'unapproved'},{'workflowVersionId':'changed'},{'status':'success'},{'data':{'parentAgentRun':{'agentId':'different-agent'}}}])
async def test_unverifiable_caller_never_reaches_worker(scoped,change):
    scope,s,identity,calls=scoped;identity.update(change)
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request())
    assert e.value.status_code==403 and not calls and not s.db.all('SELECT id FROM cv_runs')


@pytest.mark.asyncio
async def test_key_expiry_and_revoke_fail_closed(scoped):
    scope,s,_,calls=scoped
    with pytest.raises(HTTPException) as e:await scope.tool('invalid',request())
    assert e.value.status_code==401
    s.db.x('UPDATE cv_runtime_scopes SET expires=0')
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    s.db.x('UPDATE cv_runtime_scopes SET expires=9999999999')
    await scope.revoke('project-vision')
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    assert not calls


@pytest.mark.asyncio
async def test_native_scope_legacy_authorization_is_not_weakened(scoped):
    _,s,identity,calls=scoped;identity['workflowId']='legacy'
    with pytest.raises(HTTPException) as e:await s.tool({'execution_id':'1','payload':{'action':'read','path':'x'}})
    assert e.value.status_code==403 and e.value.detail=='native execution identity incomplete'
    assert not calls


@pytest.mark.asyncio
async def test_exact_replay_conflict_and_scope_revoke(scoped):
    scope,s,_,calls=scoped
    first=await scope.tool(KEY,request());second=await scope.tool(KEY,request())
    assert first==second and len(calls)==1
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(path='different.gd'))
    assert e.value.status_code==409
    await scope.revoke('project-vision')
    with pytest.raises(HTTPException):await scope.tool(KEY,request())


@pytest.mark.asyncio
async def test_reauthorization_requires_explicit_published_version(scoped):
    scope,_,_,_=scoped
    await scope.revoke('project-vision')
    with pytest.raises(HTTPException):await scope.approve('project-vision',{'workflow_version':'unreviewed'})
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    await scope.approve('project-vision',{'workflow_version':'approved-v1'})
    assert (await scope.tool(KEY,request()))['ok'] is True


@pytest.mark.asyncio
@pytest.mark.parametrize('action',['command','delete','shell','grant','infra','cancel'])
async def test_sensitive_operations_never_reach_worker(scoped,action):
    scope,_,_,calls=scoped
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(action))
    assert e.value.status_code==403 and not calls


@pytest.mark.parametrize('name',['../other','/etc/passwd','x/../y','.env','src/.secret','x\\y','x\x00y'])
def test_source_path_scope(name):
    with pytest.raises(HTTPException):project_path(name)


@pytest.mark.asyncio
async def test_model_cannot_override_project_or_command(scoped):
    scope,_,_,calls=scoped
    with pytest.raises(HTTPException):await scope.tool(KEY,request(project=999))
    with pytest.raises(HTTPException):await scope.tool(KEY,request('godot_run',argv=['sh']))
    assert not calls


@pytest.mark.asyncio
async def test_routine_write_is_create_only_or_compare_and_swap(scoped):
    scope,_,_,calls=scoped
    await scope.tool(KEY,request('write',path='new.gd',content='source'))
    assert calls[-1]['create_only'] is True
    await scope.tool(KEY,request('write',eid='2',content='changed',expected_sha256='a'*64))
    assert calls[-1]['create_only'] is False and calls[-1]['expected_sha256']=='a'*64
    # Overwriting an existing file without its current hash is refused before the executor.
    sent=len(calls)
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('write',eid='3',content='blind'))
    assert e.value.status_code==409 and e.value.detail['code']=='write_requires_hash'
    assert all(c['action']!='write' for c in calls[sent:])


@pytest.mark.asyncio
async def test_headless_export_uses_only_fixed_web_command_and_budget(scoped):
    scope,_,_,calls=scoped
    from app.convergence_scopes import EXPORT_SCRIPT
    await scope.tool(KEY,request('godot_export'))
    # A fixed, controller-owned script: stage, check, then promote. No model text reaches argv.
    assert calls[-1]['argv']==['python3','-c',EXPORT_SCRIPT]
    assert "'--export-release','Web'" in EXPORT_SCRIPT and 'export-staging' in EXPORT_SCRIPT
    assert calls[-1]['timeout']==120 and calls[-1]['budget_bytes']==256*1024**2


@pytest.mark.asyncio
async def test_parallel_operation_and_hourly_budget(scoped,monkeypatch):
    scope,s,_,calls=scoped
    import app.convergence_scopes as module
    monkeypatch.setattr(module,'BUSY_WAIT',.3)
    lock=scope.locks.setdefault('project-vision',asyncio.Lock());await lock.acquire()
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request())
    assert e.value.status_code==429 and e.value.detail['code']=='busy' and e.value.headers['Retry-After']=='5';lock.release()
    import time
    for i in range(120):s.db.x('INSERT INTO cv_scope_calls(scope,execution,created) VALUES(?,?,?)',('project-vision',str(i),time.time()-600))
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('godot_run',eid='999'))
    assert e.value.status_code==429 and not calls
    detail=e.value.detail
    assert detail['code']=='quota_exhausted' and detail['bucket']=='work' and 2990<=detail['retry_after_s']<=3001
    assert e.value.headers['Retry-After']==str(detail['retry_after_s'])


@pytest.mark.asyncio
async def test_observing_never_competes_with_work(scoped):
    scope,s,_,calls=scoped
    import time
    # The work budget is spent (the Dec 14 incident): status, list and read still answer.
    for i in range(120):s.db.x('INSERT INTO cv_scope_calls(scope,execution,created) VALUES(?,?,?)',('project-vision',str(i),time.time()))
    assert (await scope.tool(KEY,request('status',eid='7001')))['ok']
    assert (await scope.tool(KEY,request('list',eid='7002')))['ok']
    assert (await scope.tool(KEY,request('read',eid='7003')))['ok']
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('write',eid='7004',content='x'))
    assert e.value.status_code==429 and e.value.detail['bucket']=='work'
    # Observing has its own, larger, still bounded budget.
    for i in range(600):s.db.x("INSERT INTO cv_scope_calls(scope,execution,created,kind) VALUES(?,?,?,'observe')",('project-vision',str(50000+i),time.time()))
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('status',eid='7005'))
    assert e.value.status_code==429 and e.value.detail['bucket']=='observe'


@pytest.mark.asyncio
async def test_busy_caller_waits_for_its_previous_operation(scoped):
    scope,_,_,_=scoped
    lock=scope.locks.setdefault('project-vision',asyncio.Lock());await lock.acquire()
    asyncio.get_running_loop().call_later(.5,lock.release)
    assert (await scope.tool(KEY,request('status',eid='7101')))['ok']


@pytest.mark.asyncio
async def test_executor_restart_is_retried_when_nothing_was_delivered(scoped,monkeypatch):
    scope,s,_,calls=scoped
    import app.convergence_scopes as module
    monkeypatch.setattr(module.asyncio,'sleep',_instant)
    real=s.worker;failures={'n':2}
    async def flaky(body):
        if failures['n']:
            failures['n']-=1;raise httpx.ConnectError('executor restarting')
        return await real(body)
    s.worker=flaky
    result=await scope.tool(KEY,request('godot_run',eid='7201'))
    assert result['ok'] and failures['n']==0
    # Never delivered at all: a clear 503 with retry_after, not an opaque failure.
    async def down(body):raise httpx.ConnectError('executor down')
    s.worker=down
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('godot_run',eid='7202'))
    assert e.value.status_code==503 and e.value.detail['code']=='executor_unavailable' and 'Nothing was executed' in e.value.detail['message']


@pytest.mark.asyncio
async def test_a_dropped_answer_is_repeated_only_without_side_effects(scoped,monkeypatch):
    scope,s,_,calls=scoped
    import app.convergence_scopes as module
    monkeypatch.setattr(module.asyncio,'sleep',_instant)
    real=s.worker;seen=[]
    async def dropping(body):
        seen.append(body['action'])
        if body['action'] in ('read','command') and seen.count(body['action'])==1:raise httpx.RemoteProtocolError('peer closed')
        return await real(body)
    s.worker=dropping
    assert (await scope.tool(KEY,request('read',eid='7301')))['ok']
    assert seen.count('read')==2, 'a read is repeated'
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('godot_run',eid='7302'))
    assert e.value.status_code==503 and 'outcome is unknown' in e.value.detail['message']
    assert seen.count('command')==1, 'a command with side effects is never repeated blindly'


async def _instant(*_):return None


@pytest.mark.asyncio
async def test_tests_run_a_scene_without_touching_the_main_scene(scoped):
    scope,_,_,calls=scoped
    await scope.tool(KEY,request('godot_run',eid='7401',scene='res://tests/gameplay.tscn',frames=900))
    assert calls[-1]['argv']==['nova-godot4','--headless','--path','.','--fixed-fps','60','--quit-after','900','res://tests/gameplay.tscn']
    assert calls[-1]['timeout']==120
    await scope.tool(KEY,request('godot_run',eid='7402'))
    assert calls[-1]['argv'][-2:]==['--quit-after','12'] and calls[-1]['timeout']==30
    for bad in ('/etc/x.tscn','res://../x.tscn','res://.godot/x.tscn','res://a.gd',7):
        with pytest.raises(HTTPException):await scope.tool(KEY,request('godot_run',eid='7403',scene=bad))
    with pytest.raises(HTTPException):await scope.tool(KEY,request('godot_run',eid='7404',frames=10**6))


def test_export_script_refuses_diagnostic_main_scene_and_keeps_last_build(tmp_path):
    """Runs the real export script against a workspace with a fake Godot."""
    import os,subprocess,sys,textwrap
    from app.convergence_scopes import EXPORT_SCRIPT
    bin_dir=tmp_path/'bin';bin_dir.mkdir()
    fake=bin_dir/'nova-godot4'
    fake.write_text(textwrap.dedent('''\
        #!/usr/bin/env python3
        import os,pathlib,sys
        out=pathlib.Path(sys.argv[-1]);mode=os.environ.get('FAKE','ok')
        if mode=='error':print('ERROR: Parse Error in res://scripts/game.gd');sys.exit(0)
        for ext in ('.html','.js','.wasm','.pck'):
            if mode=='partial' and ext=='.wasm':continue
            out.with_suffix(ext).write_text('new'+ext)
        '''))
    fake.chmod(0o755)
    ws=tmp_path/'ws';ws.mkdir()
    (ws/'main.tscn').write_text('[gd_scene]');(ws/'probe_loop.tscn').write_text('[gd_scene]')
    for ext in ('.html','.js','.wasm','.pck'):(ws/('index'+ext)).write_text('last-good'+ext)
    def export(main,mode='ok'):
        (ws/'project.godot').write_text(f'config_version=5\n[application]\nrun/main_scene="{main}"\n')
        env={**os.environ,'PATH':str(bin_dir)+os.pathsep+os.environ['PATH'],'FAKE':mode}
        return subprocess.run([sys.executable,'-c',EXPORT_SCRIPT],cwd=ws,env=env,capture_output=True,text=True)
    r=export('res://probe_loop.tscn')
    assert r.returncode==4 and 'diagnostic scene' in r.stdout and (ws/'index.wasm').read_text()=='last-good.wasm'
    r=export('res://main.tscn','error')
    assert r.returncode==5 and 'NOT PROMOTED' in r.stdout and (ws/'index.pck').read_text()=='last-good.pck'
    r=export('res://main.tscn','partial')
    assert r.returncode==6 and (ws/'index.html').read_text()=='last-good.html'
    r=export('res://main.tscn')
    assert r.returncode==0 and all((ws/('index'+e)).read_text()=='new'+e for e in ('.html','.js','.wasm','.pck'))
    assert '"main_scene": "res://main.tscn"' in r.stdout


@pytest.mark.asyncio
async def test_independent_verification_reuses_existing_gate(scoped):
    scope,s,_,calls=scoped
    result=await scope.tool(KEY,request('verify'))
    assert result['verification']['verified'] and '/convergence/view/' in result['preview_url']
    assert [c['action'] for c in calls]==['fingerprint','verify','fingerprint']


def lab(scoped,bind=True,project=7):
    scope,s,identity,_=scoped
    if project!=7:s.db.x('INSERT INTO cv_projects VALUES(8,?,1)',('Other project',))
    rid,_=s.admit({'project':project,'message':'actual Lab request'},'lab-request-identity',{'id':'agent','activeVersionId':'agent-v1'})
    native={'agentId':'agent','threadId':'agent:webhook:conversation','runId':'native-run','toolCallId':'native-call','integrationType':'webhook'}
    identity['data']={'parentAgentRun':native}
    if bind:s.db.x('UPDATE cv_runs SET thread=?,conversation=? WHERE id=?',(native['threadId'],'conversation',rid))
    return rid


@pytest.mark.asyncio
async def test_lab_reuses_parent_admission_without_capacity_deadlock(scoped):
    scope,s,_,calls=scoped;rid=lab(scoped)
    result=await scope.tool(KEY,request())
    assert result['operation_id']==rid and calls[-1]['run']==rid
    assert s.get(rid)['state']=='running' and len(s.db.all('SELECT id FROM cv_runs'))==1
    assert await scope.tool(KEY,request())==result
    assert len(calls)==1
    with pytest.raises(HTTPException):await scope.tool(KEY,request(path='different.gd'))


@pytest.mark.asyncio
async def test_first_lab_call_binds_only_verified_context_and_native_parent(scoped):
    scope,s,identity,_=scoped;rid=lab(scoped,bind=False)
    context=scope.context_for(s.get(rid))
    result=await scope.tool(KEY,request(lab_context=context))
    assert result['operation_id']==rid and s.get(rid)['thread']==identity['data']['parentAgentRun']['threadId']
    identity['data']['parentAgentRun']['threadId']='agent:webhook:another-session'
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(eid='2',lab_context=context))
    assert e.value.status_code==403


@pytest.mark.asyncio
@pytest.mark.parametrize('bad',['forged','0'*32+'.'+'a'*64])
async def test_forged_initial_lab_context_does_not_bind_or_execute(scoped,bad):
    scope,s,_,calls=scoped;rid=lab(scoped,bind=False)
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(lab_context=bad))
    assert e.value.status_code==403 and not calls and s.get(rid)['thread'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'integrationType':'n8n_chat'},{'runId':''},{'toolCallId':''}])
async def test_real_context_still_requires_matching_native_webhook_provenance(scoped,change):
    scope,s,identity,calls=scoped;rid=lab(scoped,bind=False)
    context=scope.context_for(s.get(rid));identity['data']['parentAgentRun'].update(change)
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(lab_context=context))
    assert e.value.status_code==403 and not calls and s.get(rid)['thread'] is None


@pytest.mark.asyncio
async def test_lab_project_cancellation_and_version_boundaries(scoped):
    scope,s,identity,calls=scoped;rid=lab(scoped,project=8)
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    s.db.x('UPDATE cv_runs SET project=7,state=? WHERE id=?',('cancelled',rid))
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    s.db.x('UPDATE cv_runs SET state=?,version=? WHERE id=?',('running','different-version',rid))
    with pytest.raises(HTTPException):await scope.tool(KEY,request())
    assert not calls


@pytest.mark.asyncio
async def test_bound_lab_verification_and_revoke_keep_shared_lifecycle(scoped):
    scope,s,_,calls=scoped;rid=lab(scoped)
    result=await scope.tool(KEY,request('verify'))
    assert result['verification']['verified'] and s.get(rid)['state']=='running'
    assert s.get(rid)['result']['verification']['verified']
    await scope.tool(KEY,request('write',eid='2',content='changed',expected_sha256='a'*64))
    assert 'verification' not in s.get(rid)['result']
    await scope.revoke('project-vision')
    assert s.get(rid)['state']=='cancelled' and calls[-1]['action']=='cancel'


@pytest.mark.asyncio
async def test_versioned_read_does_not_accept_stale_content(scoped):
    scope,s,_,_=scoped;rid=lab(scoped)
    result=await scope.tool(KEY,request(expected_sha256='a'*64))
    assert result['ok'] and result['operation_id']==rid
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(eid='2',expected_sha256='b'*64))
    assert e.value.status_code==409 and s.get(rid)['state']=='running'


@pytest.mark.asyncio
@pytest.mark.parametrize('payload',[{'payload':{'action':'status'}},{'action':'status','args':{}}])
async def test_payload_errors_are_diagnostic_400_without_authorization_changes(scoped,payload):
    scope,_,_,calls=scoped
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,{'execution_id':'1','payload':payload})
    assert e.value.status_code==400 and not calls


@pytest.fixture
def files_runtime(monkeypatch):
    import importlib.util
    from pathlib import Path
    # Production runs `python3 /opt/convergence_executor.py`, which puts the script's
    # directory (with library_store.py) on sys.path; loading by file path does not.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'agent'))
    spec=importlib.util.spec_from_file_location('scoped_executor_files',Path(__file__).resolve().parents[2]/'agent/convergence_executor.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    assert module.SECRET is None
    return module


def test_large_asset_stream_is_bounded_and_detects_changes(files_runtime,tmp_path):
    import base64
    raw=b'wasm-fixture-'*(100000)
    (tmp_path/'game.wasm').write_bytes(raw)
    first=files_runtime.file_operation(tmp_path,{'action':'asset_chunk','path':'game.wasm'})
    assert first['bytes']==512*1024 and first['sha256']==hashlib.sha256(raw).hexdigest()
    second=files_runtime.file_operation(tmp_path,{'action':'asset_chunk','path':'game.wasm','offset':first['bytes'],'tag':first['tag']})
    assert base64.b64decode(second['base64'])==raw[512*1024:1024*1024]
    (tmp_path/'game.wasm').write_bytes(b'changed')
    with pytest.raises(ValueError):files_runtime.file_operation(tmp_path,{'action':'asset_chunk','path':'game.wasm','tag':first['tag']})


def test_scoped_write_needs_current_hash_and_preserves_existing_file(files_runtime,tmp_path):
    path=tmp_path/'source.gd';path.write_text('original')
    with pytest.raises(ValueError):files_runtime.file_operation(tmp_path,{'action':'write','path':'source.gd','content':'bad','create_only':True})
    with pytest.raises(ValueError):files_runtime.file_operation(tmp_path,{'action':'write','path':'source.gd','content':'bad','expected_sha256':'0'*64})
    assert path.read_text()=='original'
    files_runtime.file_operation(tmp_path,{'action':'write','path':'source.gd','content':'edited','expected_sha256':hashlib.sha256(b'original').hexdigest()})
    assert path.read_text()=='edited'


def test_worker_rejects_symlink_escape_and_oversized_asset(files_runtime,tmp_path):
    outside=tmp_path.parent/'not-in-project.txt';outside.write_text('private')
    (tmp_path/'link.txt').symlink_to(outside)
    with pytest.raises(ValueError):files_runtime.file_operation(tmp_path,{'action':'read','path':'link.txt'})
    with (tmp_path/'large.wasm').open('wb') as stream:stream.truncate(64*1024**2+1)
    with pytest.raises(ValueError):files_runtime.file_operation(tmp_path,{'action':'asset_chunk','path':'large.wasm'})


# --- Isolated agent workspaces (policy 2) -------------------------------------------------

def native(identity,agent,thread='t-'):
    identity['data']={'parentAgentRun':{'agentId':agent,'threadId':thread+agent,'runId':'r','toolCallId':'c','integrationType':'n8n_chat'}}


@pytest.mark.asyncio
async def test_unapproved_native_agent_is_refused_until_owner_grants_it(scoped):
    scope,s,identity,calls=scoped;native(identity,'LegacyNative01')
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('status'))
    assert e.value.status_code==403 and e.value.detail=='native agent is outside this scope' and not calls


@pytest.mark.asyncio
async def test_existing_agent_and_service_principal_keep_the_scope_project(scoped):
    scope,s,identity,calls=scoped
    await scope.tool(KEY,request('list',eid='1'))
    assert calls[-1]['project']==7
    native(identity,'agent')
    await scope.tool(KEY,request('list',eid='2'))
    assert calls[-1]['project']==7
    with pytest.raises(HTTPException) as e:
        identity['data']={};await scope.tool(KEY,request('list',eid='3',project='orbit'))
    assert e.value.status_code==403


async def grant(scope,s,agent='LegacyNative01'):
    async def transport(req):
        if req.url.path=='/api/v1/agents/'+agent:return httpx.Response(200,json={'id':agent,'activeVersionId':'v9'})
        raise AssertionError(str(req.url))
    original=s.client;s.client=httpx.AsyncClient(transport=httpx.MockTransport(transport))
    try:return await scope.grant_agent('project-vision',{'agent_id':agent})
    finally:await s.client.aclose();s.client=original


@pytest.mark.asyncio
async def test_granted_agent_gets_its_own_workspaces_automatically(scoped):
    scope,s,identity,calls=scoped
    assert (await grant(scope,s))['agents']==['agent','LegacyNative01']
    native(identity,'LegacyNative01')
    status=await scope.tool(KEY,request('status',eid='10'))
    assert status['workspace']=='main' and status['project_id']!=7 and 'run' in status['allowed_operations']
    created=await scope.tool(KEY,request('project_create',eid='11',project='orbit'))
    assert created['workspace']=='orbit' and created['project_id'] not in (7,status['project_id'])
    await scope.tool(KEY,request('write',eid='12',project='orbit',path='src/app.js',content='x'))
    assert calls[-1]['project']==created['project_id'] and calls[-1]['create_only'] is True
    # A first write to a new name provisions it too.
    await scope.tool(KEY,request('write',eid='13',project='atlas',path='index.html',content='<p>x</p>'))
    listed=await scope.tool(KEY,request('projects',eid='14'))
    assert [w['name'] for w in listed['workspaces']]==['main','orbit','atlas']


@pytest.mark.asyncio
async def test_workspaces_are_private_to_the_agent_that_owns_them(scoped):
    scope,s,identity,calls=scoped
    await grant(scope,s)
    native(identity,'LegacyNative01')
    orbit=(await scope.tool(KEY,request('project_create',eid='20',project='orbit')))['project_id']
    native(identity,'agent')
    # The other agent cannot reach it by name: its own namespace has no "orbit".
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('read',eid='21',project='orbit'))
    assert e.value.status_code==404
    before=len(calls)
    for bad in ({'project':7},{'project':str(orbit)},{'project':'../orbit'},{'project':'Orbit'}):
        with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('list',eid='22'+str(len(calls)),**bad))
        assert e.value.status_code in (400,404)
    assert len(calls)==before and all(c['project']!=orbit for c in calls)


@pytest.mark.asyncio
async def test_run_is_bounded_to_deterministic_programs(scoped):
    scope,s,identity,calls=scoped
    await grant(scope,s);native(identity,'LegacyNative01')
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('run',eid='29',project='orbit',argv=['node','--test']))
    assert e.value.status_code==404
    await scope.tool(KEY,request('project_create',eid='28',project='orbit'))
    result=await scope.tool(KEY,request('run',eid='30',project='orbit',argv=['node','--test'],timeout=30))
    assert result['ok'] is True and calls[-1]['action']=='command' and calls[-1]['argv']==['node','--test'] and calls[-1]['timeout']==30
    for argv in (['sh','-c','id'],['bash'],['npm','install','left-pad'],['npx','vite'],['node','/etc/passwd'],['python3','../x.py'],[],'node'):
        with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('run',eid='31'+str(argv),project='orbit',argv=argv))
        assert e.value.status_code in (400,403)
    with pytest.raises(HTTPException):await scope.tool(KEY,request('run',eid='32',project='orbit',argv=['node','a.js'],timeout=999))
    assert all(c['argv'][0]=='node' for c in calls if c['action']=='command')


@pytest.mark.asyncio
async def test_verify_and_preview_use_the_agent_workspace(scoped):
    scope,s,identity,calls=scoped
    await grant(scope,s);native(identity,'LegacyNative01')
    pid=(await scope.tool(KEY,request('project_create',eid='40',project='orbit')))['project_id']
    result=await scope.tool(KEY,request('verify',eid='41',project='orbit'))
    assert result['ok'] is True and result['preview_url'].startswith('https://lab.invalid/convergence/view/')
    assert {c['project'] for c in calls if c['action'] in ('verify','fingerprint')}=={pid}
    assert s.db.one('SELECT project FROM cv_grants ORDER BY expires DESC LIMIT 1')['project']==pid


@pytest.mark.asyncio
async def test_workspace_limit_and_revoke_cover_agent_workspaces(scoped):
    scope,s,identity,calls=scoped
    await grant(scope,s);native(identity,'LegacyNative01')
    assert MAX_WORKSPACES==32  # owner decision, 2026-12-14
    for i in range(MAX_WORKSPACES):await scope.tool(KEY,request('project_create',eid='5'+str(i).zfill(3),project='w'+str(i)))
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request('project_create',eid='59',project='one-too-many'))
    assert e.value.status_code==413
    pid=s.db.one("SELECT project FROM cv_scope_workspaces WHERE name='w1'")['project']
    s.db.x('INSERT INTO cv_grants VALUES(?,?,?,?,?,?)',('h',pid,'r','preview','{}',9999999999))
    await scope.revoke('project-vision')
    assert s.db.one("SELECT expires FROM cv_grants WHERE hash='h'")['expires']==0
    with pytest.raises(HTTPException):await scope.tool(KEY,request('status',eid='60'))


@pytest.mark.asyncio
async def test_grant_requires_a_published_agent(scoped):
    scope,s,_,_=scoped
    async def transport(req):return httpx.Response(200,json={'id':'draftagent','activeVersionId':None})
    original=s.client;s.client=httpx.AsyncClient(transport=httpx.MockTransport(transport))
    try:
        with pytest.raises(HTTPException) as e:await scope.grant_agent('project-vision',{'agent_id':'draftagent'})
        assert e.value.status_code==409
        with pytest.raises(HTTPException):await scope.grant_agent('project-vision',{'agent_id':'../x'})
    finally:await s.client.aclose();s.client=original


def test_verify_diagnosis_explains_a_blank_page():
    from app.convergence_scopes import diagnose
    blank={'report':{'viewports':[{'name':'mobile','width':390,'height':844,'mobile':True,'page_errors':[],'failed_requests':[],
        'contexts':[{'type':'2d','ok':True}],'canvases':[{'width':980,'height':2121,'rendered':False}],
        'performance':{'frames':45},'pixels':{'colors':1},'blank':True}]}}
    notes=diagnose(blank)
    assert any('Scripts ran without errors (2d context created, 45 frames)' in n and 'not a runtime restriction' in n for n in notes)
    assert any('viewport' in n and '980px' in n for n in notes)
    broken={'report':{'viewports':[{'name':'desktop','width':1280,'height':800,'page_errors':['ReferenceError: THREE is not defined'],
        'failed_requests':['https://unpkg.com/three net::ERR_FAILED'],'pixels':{'colors':1},'blank':True}]}}
    notes=diagnose(broken)
    assert any('THREE is not defined' in n for n in notes) and any('no network' in n for n in notes)
    assert diagnose({'report':{'viewports':[{'name':'mobile','width':390,'pixels':{'colors':40},'blank':False}]}})==[]
    assert diagnose(None)==[]
