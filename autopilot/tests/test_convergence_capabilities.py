"""Deterministic delegation contracts; real n8n/Godot acceptance is separate."""
import asyncio
import json
import pytest
import httpx
from fastapi import HTTPException
from app.convergence import Convergence
from app.convergence_scopes import ScopedRuntime
from app.convergence_capabilities import Capabilities,inputs_for
from app.db import DB


@pytest.fixture
async def cap(tmp_path):
    db=DB(str(tmp_path/'cv.db'));calls=[];posts=[];gate=asyncio.Event()
    policy={'wrapper':'runtime','version':'runtime-v1','operations':['status','read','write','godot_info','verify']}
    selected={'service_id':'creative','workflow_id':'creative','live_version':'creative-v1','input_schema':{'type':'object','required':['request'],'properties':{'request':{'type':'string','minLength':12}},'x-nova-runtime':policy}}
    executions={'100':{'workflowId':'creative','workflowVersionId':'creative-v1','status':'running'},'101':{'workflowId':'runtime','workflowVersionId':'runtime-v1','status':'running'}}
    async def transport(req):
        if req.url.host=='n8n':
            path=req.url.path
            if '/executions/' in path:return httpx.Response(200,json=executions[path.split('/')[-1]])
            if path.endswith('/agents/agent'):return httpx.Response(200,json={'activeVersionId':'agent-v1'})
            if path.endswith('/workflows/runtime'):return httpx.Response(200,json={'activeVersionId':'runtime-v1'})
            if path.endswith('/workflows/creative'):return httpx.Response(200,json={'activeVersionId':'creative-v1','nodes':[{'type':'n8n-nodes-base.webhook','parameters':{'authentication':'headerAuth','path':'creative'}}]})
            if path=='/webhook/creative':posts.append(json.loads(req.content));await gate.wait();return httpx.Response(200,json={'done':True})
            raise AssertionError(str(req.url))
        body=json.loads(req.content);calls.append(body);return httpx.Response(200,json={'exit_code':0,'content':'isolated','sha256':'a'*64,'bytes':0,'files':0})
    s=Convergence(db,{'tool_key':'private-test-key','api_key':'test','n8n_url':'http://n8n','worker_url':'http://worker','agent_id':'agent','tool_workflows':[]},httpx.MockTransport(transport))
    s.scopes=ScopedRuntime(s);c=Capabilities(s);s.capabilities=c
    async def services(refresh=False):return [selected]
    s.services=services
    db.x("INSERT INTO cv_projects VALUES(11,'new isolated project',1)");db.x("INSERT INTO cv_projects VALUES(7,'legacy project',1)")
    rid,_=s.admit({'project':11,'message':'deterministic test'},'capability-test',{'id':'agent','activeVersionId':'agent-v1'})
    await c.start(rid,'creative',{'request':'A real request sentence'},'call-1');await asyncio.sleep(0)
    token=posts[0]['nova_delegation']
    yield c,s,rid,token,executions,calls,gate,selected
    await s.close()


async def claim(c,t,eid='100'):return await c.claim('private-test-key',{'delegation':t,'execution_id':eid})
async def operation(c,t,**payload):return await c.runtime('private-test-key',{'delegation':t,'execution_id':'101','payload':payload})


@pytest.mark.asyncio
async def test_real_project_parent_and_exact_replay(cap):
    c,s,rid,t,_,calls,_,_=cap
    assert (await claim(c,t))['project_id']==11
    first=await operation(c,t,action='read',path='main.gd')
    assert first['operation_id']==rid and first['project_id']==11
    assert await operation(c,t,action='read',path='main.gd')==first
    assert len(calls)==1 and calls[0]['project']==11 and calls[0]['run']==rid
    assert len(s.db.all('SELECT id FROM cv_runs'))==1


@pytest.mark.asyncio
@pytest.mark.parametrize('extra',[{'project':7},{'project_id':7},{'run':'foreign'},{'lab_context':'foreign'},{'path':'../7/main.gd'}])
async def test_cross_project_override_rejected(cap,extra):
    c,_,_,t,_,calls,_,_=cap;await claim(c,t)
    with pytest.raises(HTTPException):await operation(c,t,**{'action':'read','path':'main.gd',**extra})
    assert not calls


@pytest.mark.asyncio
async def test_wrong_root_version_and_second_root_cannot_claim(cap):
    c,_,_,t,es,calls,_,_=cap
    es['102']={**es['100'],'workflowId':'foreign'}
    with pytest.raises(HTTPException):await claim(c,t,'102')
    await claim(c,t)
    es['102']={**es['100']}
    with pytest.raises(HTTPException):await claim(c,t,'102')
    es['100']['workflowVersionId']='drift'
    with pytest.raises(HTTPException):await operation(c,t,action='status')
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'workflowId':'foreign'},{'workflowVersionId':'drift'},{'status':'success'}])
async def test_unapproved_wrapper_rejected(cap,change):
    c,_,_,t,es,calls,_,_=cap;await claim(c,t);es['101'].update(change)
    with pytest.raises(HTTPException):await operation(c,t,action='read',path='main.gd')
    assert not calls


@pytest.mark.asyncio
async def test_cancelled_parent_revokes_runtime(cap):
    c,s,rid,t,_,calls,_,_=cap;await claim(c,t)
    s.db.x("UPDATE cv_runs SET state='cancelled' WHERE id=?",(rid,))
    with pytest.raises(HTTPException):await operation(c,t,action='read',path='main.gd')
    assert not calls


@pytest.mark.asyncio
async def test_secret_and_unclaimed_grant_rejected(cap):
    c,_,_,t,_,calls,_,_=cap
    with pytest.raises(HTTPException):await operation(c,t,action='status')
    with pytest.raises(HTTPException):await claim(c,'x'*48)
    with pytest.raises(HTTPException):await c.claim('wrong',{'delegation':t,'execution_id':'100'})
    assert not calls


@pytest.mark.asyncio
async def test_operation_conflict_expiry_and_limits(cap):
    c,s,_,t,_,calls,_,_=cap;await claim(c,t)
    await operation(c,t,action='read',path='main.gd')
    with pytest.raises(HTTPException) as e:await operation(c,t,action='read',path='other.gd')
    assert e.value.status_code==409
    s.db.x('UPDATE cv_delegations SET expires=0')
    with pytest.raises(HTTPException):await operation(c,t,action='read',path='main.gd')
    assert len(calls)==1


@pytest.mark.asyncio
async def test_native_binding_uses_verified_lab_context(cap):
    c,s,rid,_,es,calls,_,_=cap
    s.private['capability_tool']={'id':'tool','version':'tool-v1'}
    parent={'agentId':'agent','threadId':'agent:webhook:real-session','runId':'native-run','toolCallId':'call-1','integrationType':'webhook'}
    es['105']={'workflowId':'tool','workflowVersionId':'tool-v1','status':'running','data':{'parentAgentRun':parent}}
    context=s.scopes.context_for(s.get(rid))
    body={'execution_id':'105','payload':{'lab_context':context,'service_id':'creative','inputs':{'request':'Another real request'}}}
    # Existing active invocation prevents a duplicate orchestration, after binding.
    with pytest.raises(HTTPException) as e:await c.native('private-test-key',body)
    assert e.value.status_code==409 and s.get(rid)['thread']==parent['threadId']
    es['105']['data']['parentAgentRun']['agentId']='foreign'
    with pytest.raises(HTTPException) as e:await c.native('private-test-key',body)
    assert e.value.status_code==403 and not calls


def test_inputs_are_bounded_and_reserved_fields_rejected():
    service={'input_schema':{'properties':{'request':{'type':'string','minLength':12},'budget':{'type':'number','maximum':0.5}},'required':['request']}}
    for values in ({'request':'short'},{'request':'a'*12,'project_id':7},{'request':'a'*12,'budget':2},{'request':'a'*12,'budget':True}):
        with pytest.raises(HTTPException):inputs_for(service,values)


@pytest.mark.asyncio
async def test_real_response_needs_claim_and_independent_verification(cap):
    c,s,rid,t,_,_,gate,_=cap;await claim(c,t)
    job=next(iter(c.jobs.values()));gate.set();await job
    assert s.get(rid)['state']=='unverified'
    assert s.db.one('SELECT state FROM cv_delegations')['state']=='done'


@pytest.mark.asyncio
async def test_unclaimed_webhook_success_is_failure(cap):
    c,s,rid,_,_,_,gate,_=cap
    job=next(iter(c.jobs.values()));gate.set();await job
    assert s.get(rid)['state']=='failed'
    assert s.db.one('SELECT state FROM cv_delegations')['state']=='failed'


@pytest.mark.asyncio
@pytest.mark.parametrize('expected,state',[('COMPLETE','unverified'),(True,'succeeded')])
async def test_service_quality_verdict_and_independent_verification_are_both_required(cap,expected,state):
    c,s,rid,t,_,_,gate,selected=cap
    # Configure the fixture's approved policy; the response remains {done:true}.
    selected['input_schema']['x-nova-runtime']['completion']={'field':'done','value':expected}
    await claim(c,t)
    s.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps({'verification':{'verified':True}}),rid))
    job=next(iter(c.jobs.values()));gate.set();await job
    assert s.get(rid)['state']==state


@pytest.mark.asyncio
async def test_catalog_discovery_uses_same_native_identity(cap):
    c,s,rid,_,es,calls,_,selected=cap
    selected.update(title='Creative service',description='Approved service')
    s.private['capability_tool']={'id':'tool','version':'tool-v1'}
    es['105']={'workflowId':'tool','workflowVersionId':'tool-v1','status':'running','data':{'parentAgentRun':{
        'agentId':'agent','threadId':'agent:webhook:real-session','runId':'native-run','toolCallId':'call-1','integrationType':'webhook'}}}
    response=await c.native('private-test-key',{'execution_id':'105','payload':{'action':'list','lab_context':s.scopes.context_for(s.get(rid))}})
    assert response['services'][0]['service_id']=='creative' and 'x-nova-runtime' not in response['services'][0]['input_schema']
    assert not calls
