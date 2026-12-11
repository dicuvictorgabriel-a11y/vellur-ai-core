"""Deterministic authorization and replay checks for explicit workflow service principals."""
import asyncio
import hashlib
import json

from fastapi import HTTPException
import httpx
import pytest

from app.convergence import Convergence
from app.convergence_scopes import ScopedRuntime,project_path
from app.db import DB

KEY='test-only-scope-key-'+40*'x'


@pytest.fixture
async def scoped(tmp_path):
    db=DB(str(tmp_path/'cv.db'));calls=[]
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
        else:result={'exit_code':0,'path':body.get('path'),'sha256':'a'*64,'content':'source'}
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
    await scope.tool(KEY,request('write',content='source'))
    assert calls[-1]['create_only'] is True
    await scope.tool(KEY,request('write',eid='2',content='changed',expected_sha256='a'*64))
    assert calls[-1]['create_only'] is False and calls[-1]['expected_sha256']=='a'*64


@pytest.mark.asyncio
async def test_headless_export_uses_only_fixed_web_command_and_budget(scoped):
    scope,_,_,calls=scoped
    await scope.tool(KEY,request('godot_export'))
    assert calls[-1]['argv']==['nova-godot4','--headless','--path','.','--export-release','Web','index.html']
    assert calls[-1]['timeout']==120 and calls[-1]['budget_bytes']==256*1024**2


@pytest.mark.asyncio
async def test_parallel_operation_and_hourly_budget(scoped):
    scope,s,_,calls=scoped
    lock=scope.locks.setdefault('project-vision',asyncio.Lock());await lock.acquire()
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request())
    assert e.value.status_code==429;lock.release()
    import time
    for i in range(120):s.db.x('INSERT INTO cv_scope_calls VALUES(?,?,?)',('project-vision',str(i),time.time()))
    with pytest.raises(HTTPException) as e:await scope.tool(KEY,request(eid='999'))
    assert e.value.status_code==429 and not calls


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
    await scope.tool(KEY,request('write',eid='2',content='changed'))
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
def files_runtime():
    import importlib.util
    from pathlib import Path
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
