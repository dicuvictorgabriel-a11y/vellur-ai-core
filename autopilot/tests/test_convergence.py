"""Deterministic contracts complement (not replace) the recorded live n8n/browser proof."""
import asyncio
import json
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
import httpx
import pytest

from app.convergence import Convergence, PREFIX, register
from app.convergence_telegram import register as telegram_register
from app.db import DB


@pytest.fixture
async def cv(tmp_path):
    db=DB(str(tmp_path/'cv.db'))
    private={'n8n_url':'http://n8n','worker_url':'http://worker','api_key':'test-api-key',
        'channel_key':'test-channel-key','tool_key':'test-tool-key','agent_id':'agent1','tool_workflows':['tool1'],
        'data_dir':str(tmp_path),'telegram_owner_id':'12345','synapse_key':'test-synapse-key'}
    calls=[]
    agent={'id':'agent1','activeVersionId':'version1'}
    service=None
    async def transport(req):
        body=json.loads(req.content) if req.content else {}
        calls.append((req.method,str(req.url),body))
        if req.url.host=='worker':
            assert req.headers['X-Convergence-Key']=='test-tool-key'
            assert 'x-n8n-api-key' not in req.headers
            if body['action']=='fingerprint':return httpx.Response(200,json={'fingerprint':'source1','files':{'index.html':'sha'}})
            if body['action']=='verify':return httpx.Response(200,json={'verified':True,'manifest':{'index.html':'sha'},'report':{'ok':True}})
            return httpx.Response(200,json={'path':body.get('path'),'sha256':'sha','content':'hello'})
        if req.url.path=='/api/v1/agents/agent1':return httpx.Response(200,json=agent)
        if req.url.path=='/api/v1/executions/child1':
            return httpx.Response(200,json={'workflowId':'tool1','data':{'parentAgentRun':{
                'agentId':'agent1','threadId':'agent1:webhook:conv1','runId':'native-run1','toolCallId':'call1'}}})
        if req.url.path=='/agent-webhook/agent1/responses':
            assert req.headers['X-Convergence-Channel']=='test-channel-key'
            assert 'x-n8n-api-key' not in req.headers
            value={'conversation':{'id':'conv1'},'output':[{'type':'approval_request','id':'call1','arguments':'{}',
                'url':'https://n8n.example/agent-webhook/agent1/approvals/conv1/native-run1/call1'}]}
            return httpx.Response(200,json=value)
        if req.url.path=='/agent-webhook/agent1/approvals/conv1/native-run1/call1':
            if body['approved']:
                await service.tool({'execution_id':'child1','payload':{'action':'write','path':'index.html','content':'hello','project':999,'run':'forged'}})
            return httpx.Response(200,json={'conversation':{'id':'conv1'},'output':[{'type':'message','content':[{'type':'output_text','text':'Agent finished'}]}]})
        raise AssertionError('unexpected network request '+str(req.url))
    service=Convergence(db,private,httpx.MockTransport(transport))
    db.x('INSERT INTO cv_projects VALUES(1,?,1)',('Test project',))
    yield service,agent,calls
    await service.close()


def admit(service,agent,key='same-request-key',**extra):
    return service.admit({'project':1,'message':'Implement the requested change',**extra},key,agent)


@pytest.mark.asyncio
async def test_admission_replay_conflict_and_capacity(cv):
    s,a,_=cv;rid,fresh=admit(s,a)
    assert fresh
    assert admit(s,a)==(rid,False)
    with pytest.raises(HTTPException) as e:admit(s,a,message='Different input')
    assert e.value.status_code==409
    with pytest.raises(HTTPException):admit(s,a,key='another-request-key')
    assert len(s.db.all('SELECT id FROM cv_runs'))==1


@pytest.mark.asyncio
@pytest.mark.parametrize('project,message,key',[(True,'hello','long-enough-key'),(999,'hello','long-enough-key'),(1,'','long-enough-key'),(1,'hello','short')])
async def test_invalid_admission_never_creates_work(cv,project,message,key):
    s,a,calls=cv
    with pytest.raises(HTTPException):s.admit({'project':project,'message':message},key,a)
    assert not calls and not s.db.all('SELECT id FROM cv_runs')


@pytest.mark.asyncio
async def test_native_approval_before_effect_and_independent_verification(cv):
    s,a,calls=cv;rid,_=admit(s,a)
    await s.turn(rid,{'message':'Implement the requested change'})
    assert s.get(rid)['state']=='waiting_approval'
    assert not [c for c in calls if c[1].startswith('http://worker')]
    s.approve(rid,'call1',True)
    await s.jobs[rid]
    writes=[c[2] for c in calls if c[1].startswith('http://worker') and c[2].get('action')=='write']
    assert len(writes)==1 and writes[0]['project']==1 and writes[0]['run']==rid
    assert s.get(rid)['state']=='unverified'  # model text cannot grant verified success
    await s.verify(rid);await s.jobs[rid]
    assert s.get(rid)['state']=='succeeded'
    assert '/convergence/view/' in s.get(rid)['result']['preview_url']


@pytest.mark.asyncio
async def test_reject_approval_has_no_side_effect(cv):
    s,a,calls=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    s.approve(rid,'call1',False);await s.jobs[rid]
    assert not [c for c in calls if c[1].startswith('http://worker')]


@pytest.mark.asyncio
async def test_approval_replay_and_wrong_call_refused(cv):
    s,a,_=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    with pytest.raises(HTTPException):s.approve(rid,'other-call',True)
    s.approve(rid,'call1',False)
    with pytest.raises(HTTPException):s.approve(rid,'call1',True)
    await s.jobs[rid]


@pytest.mark.asyncio
async def test_cancel_invalidates_native_approval_and_kills_runtime(cv):
    s,a,calls=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    await s.cancel(rid)
    assert s.get(rid)['state']=='cancelled'
    assert any(c[2].get('action')=='cancel' for c in calls)
    with pytest.raises(HTTPException):s.approve(rid,'call1',True)
    with pytest.raises(HTTPException):await s.tool({'execution_id':'child1','payload':{'action':'write','path':'x','content':'x'}})
    assert not any(c[2].get('action')=='write' for c in calls)


@pytest.mark.asyncio
async def test_release_change_rejected_before_native_resume(cv):
    s,a,calls=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    a['activeVersionId']='version2'
    s.approve(rid,'call1',True);await s.jobs[rid]
    assert s.get(rid)['state']=='failed'
    assert not any(c[2].get('action')=='write' for c in calls)


@pytest.mark.asyncio
async def test_native_tool_replay_exactly_one_runtime_operation(cv):
    s,a,calls=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    op={'execution_id':'child1','payload':{'action':'write','path':'x','content':'x'}}
    first=await s.tool(op);second=await s.tool(op)
    assert first==second
    assert len([c for c in calls if c[2].get('action')=='write'])==1
    with pytest.raises(HTTPException):await s.tool({'execution_id':'child1','payload':{'action':'write','path':'x','content':'changed'}})


@pytest.mark.asyncio
async def test_source_cache_reuses_independent_verification(cv):
    s,a,calls=cv;rid,_=admit(s,a)
    s.db.x("UPDATE cv_runs SET state='unverified' WHERE id=?",(rid,))
    await s.verify(rid);await s.jobs[rid]
    await s.verify(rid);await s.jobs[rid]
    assert len([c for c in calls if c[2].get('action')=='verify'])==1
    assert s.get(rid)['result']['verification_cache_hit'] is True


@pytest.mark.asyncio
async def test_revision_preserves_project_and_native_conversation(cv):
    s,a,_=cv;rid,_=admit(s,a);await s.turn(rid,{'message':'request'})
    s.db.x("UPDATE cv_runs SET state='unverified' WHERE id=?",(rid,))
    next_id,_=admit(s,a,key='next-request-key',revision_of=rid)
    assert s.get(next_id)['conversation']=='conv1'
    assert s.get(next_id)['project']==1


@pytest.mark.asyncio
async def test_attachment_binary_receipt_is_project_scoped(cv):
    s,_,calls=cv
    r=await s.attach(1,'reference.png',b'\x89PNG\r\n\x1a\n')
    assert r['project_id']==1
    assert s.db.one('SELECT name FROM cv_attachments WHERE id=?',(r['id'],))['name']=='reference.png'
    assert any(c[2].get('action')=='write_binary' for c in calls)
    with pytest.raises(HTTPException):await s.attach(1,'../escape.png',b'x')
    with pytest.raises(HTTPException):await s.attach(2,'reference.png',b'x')


@pytest.mark.asyncio
async def test_telegram_contract_refuses_metadata_only_image_and_wrong_owner(cv):
    s,_,_=cv;app=FastAPI();telegram_register(app,s,s.private)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        headers={'X-Synapse-Token':'test-synapse-key'}
        r=await client.post('/synapse/internal/telegram-execute',headers=headers,json={'chat_id':'999'})
        assert r.status_code==403
        r=await client.post('/synapse/internal/telegram-execute',headers=headers,json={'chat_id':'12345','task_id':'tg-123-12345','request':'Build the reference','attachment_kind':'photo'})
        assert r.status_code==422
        r=await client.post('/synapse/internal/telegram-status',json={'chat_id':'12345','job_id':'x'})
        assert r.status_code==401
    assert not s.db.all('SELECT id FROM cv_runs')
