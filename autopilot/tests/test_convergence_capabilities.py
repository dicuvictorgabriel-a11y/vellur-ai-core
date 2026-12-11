"""Deterministic delegation contracts; real n8n/Godot acceptance is separate."""
import asyncio
import json
import pytest
import httpx
from fastapi import HTTPException
from app.convergence import Convergence,digest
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
    stamp={'service_id':'creative','version':'creative-v1','inputs_digest':digest(body['payload']['inputs'])}
    s.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps({'approvals':[{'id':'call-1','name':'nova_service','service_release':stamp}]}),rid))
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


@pytest.mark.asyncio
async def test_project_preflight_is_read_only_and_rejects_unknown_projects(cap):
    c,s,rid,_,_,calls,_,_=cap
    before=len(s.db.all('SELECT id FROM cv_delegations'))
    result=await c.preflight(11,'creative',{'request':'A real request sentence'})
    assert result['eligible'] and not result['invoked'] and result['project_id']==11
    assert result['approved_version']=='creative-v1' and result['requires_native_approval']
    with pytest.raises(HTTPException):await c.preflight(999,'creative',{'request':'A real request sentence'})
    assert len(s.db.all('SELECT id FROM cv_delegations'))==before and not calls


@pytest.mark.asyncio
async def test_discovery_identity_cannot_invoke_paid_services(cap):
    c,s,rid,_,es,calls,_,selected=cap
    selected.update(title='Creative service',description='Approved service')
    s.private['capability_discovery']={'id':'discover','version':'discover-v1','read_only':True}
    es['106']={'workflowId':'discover','workflowVersionId':'discover-v1','status':'running','data':{'parentAgentRun':{
        'agentId':'agent','threadId':'agent:webhook:real-session','runId':'native-run','toolCallId':'call-1','integrationType':'webhook'}}}
    context=s.scopes.context_for(s.get(rid))
    body={'execution_id':'106','payload':{'action':'list','lab_context':context}}
    assert (await c.native('private-test-key',body))['services'][0]['service_id']=='creative'
    body['payload']={'service_id':'creative','inputs':{'request':'Do not execute'},'lab_context':context}
    with pytest.raises(HTTPException) as e:await c.native('private-test-key',body)
    assert e.value.status_code==403 and not calls


@pytest.fixture
async def approval_cv(tmp_path):
    db=DB(str(tmp_path/'approvals.db'));calls=[]
    selected={'service_id':'creative','workflow_id':'creative','live_version':'creative-v1','input_schema':{'type':'object','required':['request'],
        'properties':{'request':{'type':'string','minLength':12}},'x-nova-runtime':{'wrapper':'runtime','version':'runtime-v1','operations':['read']}}}
    state={'available':True,'action':'invoke'}
    async def transport(req):
        calls.append(req.url.path)
        if req.url.path=='/api/v1/agents/agent':return httpx.Response(200,json={'id':'agent','activeVersionId':'agent-v1'})
        if req.url.path=='/api/v1/workflows/runtime':return httpx.Response(200,json={'activeVersionId':'runtime-v1'})
        if req.url.path=='/agent-webhook/agent/responses':
            payload={'action':state['action'],'service_id':'creative','inputs':{'request':'A real request sentence'},'lab_context':'private-correlation'}
            return httpx.Response(200,json={'conversation':{'id':'conversation'},'output':[{'type':'approval_request','name':'nova_service','id':'approve1',
                'arguments':json.dumps({'payload':json.dumps(payload)}),'url':'https://n8n.invalid/agent-webhook/agent/approvals/conversation/run1/approve1'}]})
        if req.url.path=='/agent-webhook/agent/approvals/conversation/run1/approve1':
            assert json.loads(req.content)['approved'] is True
            return httpx.Response(200,json={'conversation':{'id':'conversation'},'output':[]})
        raise AssertionError('unexpected request '+req.url.path)
    s=Convergence(db,{'tool_key':'private-test-key','api_key':'test','channel_key':'test-channel','n8n_url':'http://n8n','worker_url':'http://worker','agent_id':'agent','tool_workflows':[]},httpx.MockTransport(transport))
    s.capabilities=Capabilities(s)
    async def services(refresh=False):
        if state['available']=='error':raise httpx.ConnectError('fixture availability lookup failed')
        return [selected] if state['available'] else []
    s.services=services;db.x("INSERT INTO cv_projects VALUES(11,'AFTERLIGHT contract fixture',1)")
    rid,_=s.admit({'project':11,'message':'No real model calls'},'approval-preflight-test',{'id':'agent','activeVersionId':'agent-v1'})
    yield s,rid,state,selected,calls
    await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('action,available',[('invoke',False),('list',True)])
async def test_unavailable_or_discovery_call_never_becomes_an_actionable_approval(approval_cv,action,available):
    s,rid,state,_,calls=approval_cv;state.update(action=action,available=available)
    await s.turn(rid,{'message':'No real model calls'})
    row=s.get(rid)
    assert row['state']=='unverified' and not row['result']['approvals'] and row['result']['blocked_approvals']
    assert row['result']['native_session_blocked']
    with pytest.raises(HTTPException):s.approve(rid,'approve1',True)
    assert not any('/approvals/' in p or '/webhook/' in p for p in calls)
    revision,_=s.admit({'project':11,'message':'New request','revision_of':rid},'fresh-session-on-block',{'id':'agent','activeVersionId':'agent-v1'})
    assert s.get(revision)['conversation'] is None and s.get(revision)['project']==11


@pytest.mark.asyncio
@pytest.mark.parametrize('change',['unavailable','release'])
async def test_service_revalidated_before_approval_resume(approval_cv,change):
    s,rid,state,selected,calls=approval_cv
    await s.turn(rid,{'message':'No real model calls'})
    assert s.get(rid)['result']['approvals'][0]['service_release']['version']=='creative-v1'
    if change=='unavailable':state['available']=False
    else:selected['live_version']='creative-v2'
    s.approve(rid,'approve1',True);await s.jobs[rid]
    assert s.get(rid)['state']=='unverified' and not s.get(rid)['result']['approvals']
    assert not any('/approvals/' in p for p in calls)


@pytest.mark.asyncio
async def test_valid_paid_service_still_requires_explicit_native_approval(approval_cv):
    s,rid,_,_,calls=approval_cv
    await s.turn(rid,{'message':'No real model calls'})
    assert s.get(rid)['state']=='waiting_approval'
    assert not any('/approvals/' in p for p in calls)
    s.approve(rid,'approve1',True);await s.jobs[rid]
    assert len([p for p in calls if '/approvals/' in p])==1


@pytest.mark.asyncio
@pytest.mark.parametrize('before_display',[True,False])
async def test_catalog_transport_failure_cannot_leave_actionable_approval(approval_cv,before_display):
    s,rid,state,_,calls=approval_cv
    if before_display:state['available']='error'
    await s.turn(rid,{'message':'No real model calls'})
    if not before_display:
        state['available']='error';s.approve(rid,'approve1',True);await s.jobs[rid]
    result=s.get(rid)['result']
    assert not result['approvals'] and result['blocked_approvals'][0]['code']==503
    assert not any('/approvals/' in p for p in calls)
