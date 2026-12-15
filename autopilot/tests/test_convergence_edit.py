"""T1-T15: structured payloads, exact-text edit, session-known hashes and atomic writes.

The controller runs unchanged against the real executor file logic (in process, on a
temporary directory), so hash checks and atomic replacement are the production code.
"""
import hashlib
import json
import os

from fastapi import HTTPException
import httpx
import pytest

from app.convergence import Convergence
from app.convergence_scopes import ScopedRuntime, apply_edits, edit_specs
from app.db import DB

KEY='test-only-scope-key-'+40*'x'
sha=lambda t:hashlib.sha256(t.encode()).hexdigest()


@pytest.fixture
def executor(monkeypatch):
    import importlib.util
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'agent'))
    spec=importlib.util.spec_from_file_location('edit_executor_files',Path(__file__).resolve().parents[2]/'agent/convergence_executor.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


@pytest.fixture
async def rt(tmp_path,executor):
    db=DB(str(tmp_path/'cv.db'));root=tmp_path/'work';root.mkdir();calls=[];hooks={}
    identity={'workflowId':'wrapper','workflowVersionId':'approved-v1','status':'running',
        'data':{'parentAgentRun':{'agentId':'agent','threadId':'thread-1','runId':'r','toolCallId':'c','integrationType':'n8n_chat'}}}
    async def transport(req):
        if req.url.host=='n8n':
            if req.url.path.startswith('/api/v1/executions/'):return httpx.Response(200,json=identity)
            if req.url.path=='/api/v1/workflows/wrapper':return httpx.Response(200,json={'id':'wrapper','activeVersionId':'approved-v1'})
            raise AssertionError(str(req.url))
        body=json.loads(req.content);calls.append(body)
        if body['action']=='write' and 'before_write' in hooks:hooks.pop('before_write')()
        project=root/str(body['project']);project.mkdir(exist_ok=True)
        try:return httpx.Response(200,json=executor.file_operation(project,body))
        except (ValueError,OSError,KeyError):return httpx.Response(400,json={'error':'invalid_operation'})
    s=Convergence(db,{'n8n_url':'http://n8n','worker_url':'http://worker','api_key':'k','tool_key':'t','agent_id':'agent','tool_workflows':['legacy'],
        'public_origin':'https://lab.invalid','data_dir':str(tmp_path)},httpx.MockTransport(transport))
    db.x('INSERT INTO cv_projects VALUES(7,?,1)',('VISION',))
    scope=ScopedRuntime(s)
    await scope.create({'id':'project-vision','project':7,'secret_hash':hashlib.sha256(KEY.encode()).hexdigest(),'workflow_id':'wrapper','workflow_version':'approved-v1','agents':['agent']})
    counter=iter(range(1,10**6))
    async def call(payload,raw=False):
        return await scope.tool(KEY,{'execution_id':str(next(counter)),'payload':payload if raw else payload})
    state={'scope':scope,'s':s,'identity':identity,'calls':calls,'hooks':hooks,'call':call,'executor':executor}
    yield state
    await s.close()


def disk(rt,path):
    # The agent's main workspace is a provisioned project; find the file wherever it lives.
    hits=[p for p in (rt['s'].private['data_dir'] and __import__('pathlib').Path(rt['s'].private['data_dir'])/'work').rglob(path)]
    return hits[0].read_text() if hits else None


async def expect(coro,status,code=None):
    with pytest.raises(HTTPException) as e:await coro
    assert e.value.status_code==status,e.value.detail
    if code:assert e.value.detail['code']==code,e.value.detail
    return e.value.detail


async def create(rt,path='src/game.js',content='let a = 1;\nlet b = 2;\nlet b2 = 2;\n'):
    return await rt['call']({'action':'write','path':path,'content':content})


# T1
@pytest.mark.asyncio
async def test_t1_string_payload_with_broken_escaping_is_a_positioned_400(rt):
    bad='{"action":"write","path":"a.js","content":"say "hi"\n"}'
    d=await expect(rt['call'](bad),400,'payload_not_json')
    assert d['at']>0 and d['line']>=1 and 'object' in d['message'] and not rt['calls']


# T2
@pytest.mark.asyncio
async def test_t2_object_and_string_payloads_are_equivalent(rt):
    a=await rt['call']({'action':'write','path':'a.js','content':'x'})
    b=await rt['call'](json.dumps({'action':'write','path':'b.js','content':'x'}))
    assert a['sha256']==b['sha256']==sha('x') and a['ok'] and b['ok']


# T3
@pytest.mark.asyncio
async def test_t3_unique_edit_changes_only_that_text_and_returns_new_hash(rt):
    await create(rt)
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a = 1;','new':'let a = 10;'}]})
    assert r['replaced']==[1] and r['sha256']==sha('let a = 10;\nlet b = 2;\nlet b2 = 2;\n') and 'content' not in r
    assert disk(rt,'game.js')=='let a = 10;\nlet b = 2;\nlet b2 = 2;\n'


# T4
@pytest.mark.asyncio
async def test_t4_no_match_and_whitespace_hints_write_nothing(rt):
    await create(rt,content='function f() {\n    return 1;\n}\n')
    d=await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'return 2;','new':'x'}]}),422,'edit_no_match')
    assert d['edit']==0 and 'Nothing was written' in d['message']
    d=await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'\treturn 1;\n\t}','new':'x'}]}),422,'edit_no_match')
    assert 'line(s) [2]' in d['hint'] or 'line 2' in d['hint']
    assert disk(rt,'game.js')=='function f() {\n    return 1;\n}\n'


# T5
@pytest.mark.asyncio
async def test_t5_ambiguous_match_lists_lines_and_writes_nothing(rt):
    await create(rt)
    d=await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':' = 2;','new':' = 3;'}]}),422,'edit_ambiguous')
    assert d['matches']==2 and d['lines']==[2,3]
    assert disk(rt,'game.js')=='let a = 1;\nlet b = 2;\nlet b2 = 2;\n'


# T6
@pytest.mark.asyncio
async def test_t6_replace_all_is_explicit_and_counted(rt):
    await create(rt)
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':' = 2;','new':' = 3;','all':True}]})
    assert r['replaced']==[2] and disk(rt,'game.js')=='let a = 1;\nlet b = 3;\nlet b2 = 3;\n'


# T7
@pytest.mark.asyncio
async def test_t7_multi_edit_is_all_or_nothing(rt):
    await create(rt)
    before=disk(rt,'game.js');writes=sum(c['action']=='write' for c in rt['calls'])
    await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a = 1;','new':'let a = 5;'},{'old':'missing','new':'y'}]}),422,'edit_no_match')
    assert disk(rt,'game.js')==before and sum(c['action']=='write' for c in rt['calls'])==writes
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a = 1;','new':'let a = 5;'},{'old':'let a = 5;','new':'let a = 6;'}]})
    assert r['replaced']==[1,1] and disk(rt,'game.js').startswith('let a = 6;')


# T8
@pytest.mark.asyncio
async def test_t8_stale_expected_hash_is_refused_for_edit_and_write(rt):
    await create(rt)
    for p in ({'action':'edit','path':'src/game.js','edits':[{'old':'let a','new':'var a'}],'expected_sha256':'0'*64},
              {'action':'write','path':'src/game.js','content':'blind','expected_sha256':'0'*64}):
        d=await expect(rt['call'](p),409,'write_conflict')
        assert d['next_action']=={'action':'read','path':'src/game.js'} and 'sha256' not in json.dumps(d).replace('expected_sha256','')
    assert disk(rt,'game.js')=='let a = 1;\nlet b = 2;\nlet b2 = 2;\n'


# T9
@pytest.mark.asyncio
async def test_t9_change_between_read_and_write_is_a_conflict_not_a_retry(rt):
    await create(rt)
    path=[p for p in __import__('pathlib').Path(rt['s'].private['data_dir']).rglob('game.js')][0]
    rt['hooks']['before_write']=lambda:path.write_text('someone else\n')
    reads=sum(c['action']=='read' for c in rt['calls'])
    await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a = 1;','new':'let a = 9;'}]}),409,'write_conflict')
    assert path.read_text()=='someone else\n' and sum(c['action']=='read' for c in rt['calls'])==reads+1
    # The remembered hash is dropped: the next blind write must read first.
    await expect(rt['call']({'action':'write','path':'src/game.js','content':'x'}),409,'write_requires_hash')


# T10 is checked against n8n itself (workflow-input schema); see PROPOSAL.md.

# T11
@pytest.mark.asyncio
async def test_t11_own_last_write_lets_the_caller_omit_the_hash(rt):
    await create(rt)
    r=await rt['call']({'action':'write','path':'src/game.js','content':'v2'})
    assert r['sha256']==sha('v2')
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'v2','new':'v3'}]})
    assert disk(rt,'game.js')=='v3'
    r=await rt['call']({'action':'read','path':'src/game.js'})
    await rt['call']({'action':'write','path':'src/game.js','content':'v4'})
    assert disk(rt,'game.js')=='v4'


# T12
@pytest.mark.asyncio
async def test_t12_other_thread_or_external_change_is_never_overwritten(rt):
    await create(rt)
    rt['identity']['data']['parentAgentRun']['threadId']='thread-2'
    await expect(rt['call']({'action':'write','path':'src/game.js','content':'other'}),409,'write_requires_hash')
    await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a','new':'var a'}]}),409,'write_requires_hash')
    rt['identity']['data']['parentAgentRun']['threadId']='thread-1'
    path=[p for p in __import__('pathlib').Path(rt['s'].private['data_dir']).rglob('game.js')][0]
    path.write_text('changed by run\n')
    d=await expect(rt['call']({'action':'write','path':'src/game.js','content':'mine'}),409,'write_conflict')
    assert sha('changed by run\n') not in json.dumps(d) and path.read_text()=='changed by run\n'


# T13
@pytest.mark.asyncio
async def test_t13_after_restart_the_existing_rule_applies(rt):
    await create(rt)
    rt['scope'].known.clear()
    await expect(rt['call']({'action':'write','path':'src/game.js','content':'x'}),409,'write_requires_hash')
    r=await rt['call']({'action':'read','path':'src/game.js'})
    await rt['call']({'action':'write','path':'src/game.js','content':'x','expected_sha256':r['sha256']})
    assert disk(rt,'game.js')=='x'


# T14
def test_t14_failed_write_leaves_the_original_and_no_temp_file(executor,tmp_path,monkeypatch):
    (tmp_path/'game.js').write_text('original')
    def boom(*a):raise OSError('disk full')
    monkeypatch.setattr(executor.os,'replace',boom)
    with pytest.raises(OSError):
        executor.file_operation(tmp_path,{'action':'write','path':'game.js','content':'new','expected_sha256':sha('original')})
    assert (tmp_path/'game.js').read_text()=='original' and sorted(os.listdir(tmp_path))==['game.js']
    monkeypatch.undo()
    executor.file_operation(tmp_path,{'action':'write','path':'game.js','content':'new','expected_sha256':sha('original')})
    assert (tmp_path/'game.js').read_text()=='new' and oct((tmp_path/'game.js').stat().st_mode&0o777)=='0o600'


# T15
@pytest.mark.asyncio
@pytest.mark.parametrize('payload,status',[
    ({'action':'edit','path':'src/game.js','edits':[{'old':'','new':'x'}]},400),
    ({'action':'edit','path':'src/game.js','edits':[]},400),
    ({'action':'edit','path':'src/game.js','edits':[{'old':'a','new':'a'}]},400),
    ({'action':'edit','path':'src/game.js','edits':[{'old':'a','new':'a'},{'old':'b','new':'b'}]},400),
    ({'action':'edit','path':'src/game.js','edits':[{'old':'a','new':'b','regex':True}]},400),
    ({'action':'edit','path':'../escape.js','edits':[{'old':'a','new':'b'}]},403),
    ({'action':'edit','path':'src/game.js','edits':[{'old':'a','new':'b'}],'content':'x'},400),
    ({'action':'edit','path':'src/missing.js','edits':[{'old':'a','new':'b'}]},404),
])
async def test_t15_invalid_edits_are_refused_before_any_write(rt,payload,status):
    await create(rt)
    writes=sum(c['action']=='write' for c in rt['calls'])
    await expect(rt['call'](payload),status)
    assert sum(c['action']=='write' for c in rt['calls'])==writes


@pytest.mark.asyncio
async def test_t15_edit_result_over_one_mib_is_refused(rt):
    await create(rt,content='X')
    await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'X','new':'Y'*(1024**2+1)}]}),413)
    assert disk(rt,'game.js')=='X'


def test_apply_edits_matches_reference_semantics():
    assert apply_edits('aXbXc',edit_specs([{'old':'X','new':'-','all':True}]))==('a-b-c',[2])
    assert apply_edits('abc',edit_specs([{'old':'b','new':''}]))==('ac',[1])


@pytest.mark.asyncio
async def test_granted_roblox_agent_gets_isolated_workspaces_and_edit(rt):
    """Mirrors the live grant: Legacy owns named workspaces, a second agent is added later."""
    scope=rt['scope'];run=rt['identity']['data']['parentAgentRun']
    scope.db.x("UPDATE cv_runtime_scopes SET agents=? WHERE id='project-vision'",(json.dumps(['agent','roblox']),))
    await create(rt)                                     # Legacy ('agent') main workspace
    await rt['call']({'action':'write','project':'arena','path':'a.js','content':'legacy'})
    legacy={w['name']:w['project'] for w in scope.workspaces({'id':'project-vision'},'agent')}
    run.update(agentId='roblox',threadId='roblox-thread')
    r=await rt['call']({'action':'write','path':'src/game.js','content':'roblox v1'})
    mine={w['name']:w['project'] for w in scope.workspaces({'id':'project-vision'},'roblox')}
    assert mine['main'] not in (7,*legacy.values()) and r['project_id']==mine['main']
    # Legacy's named workspace and files are invisible: the name is per agent.
    await expect(rt['call']({'action':'read','project':'arena','path':'a.js'}),404)
    # Same path in its own workspace is independent; Legacy's file is not a known hash for it.
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'v1','new':'v2'}]})
    assert r['replaced']==[1]
    run.update(agentId='agent',threadId='thread-1')
    assert (await rt['call']({'action':'read','path':'src/game.js'}))['content']=='let a = 1;\nlet b = 2;\nlet b2 = 2;\n'
    # An agent outside the scope is still refused before any executor call.
    run.update(agentId='stranger');sent=len(rt['calls'])
    await expect(rt['call']({'action':'status'}),403)
    assert len(rt['calls'])==sent


# Read failures say why, so the agent does not probe for the cause.
@pytest.mark.asyncio
async def test_read_missing_file_is_404_with_the_workspace_files(rt):
    await create(rt)
    detail=await expect(rt['call']({'action':'read','path':'src/app.js'}),404,'read_no_file')
    assert detail['path']=='src/app.js' and 'src/game.js' in detail['files'] and detail['files_total']>=1
    assert not any(f.startswith('.') or '/.' in f for f in detail['files'])


@pytest.mark.asyncio
@pytest.mark.parametrize('path',['deps/npm/three@0.180.0/build/three.module.js','./deps/npm/three@0.180.0/examples/jsm/postprocessing/EffectComposer.js'])
async def test_read_of_the_dependency_library_is_explained(rt,path):
    await create(rt)
    detail=await expect(rt['call']({'action':'read','path':path}),400,'read_library_path')
    assert 'deps_list' in detail['message']


@pytest.mark.asyncio
async def test_read_of_an_unreadable_existing_file_is_read_rejected(rt):
    await create(rt)
    from pathlib import Path
    game=next((Path(rt['s'].private['data_dir'])/'work').rglob('src/game.js'))
    (game.parent/'big.bin').write_bytes(b'x'*(1024**2+1))
    await expect(rt['call']({'action':'read','path':'src/big.bin'}),400,'read_rejected')
    ok=await rt['call']({'action':'read','path':'src/game.js'})
    assert ok['sha256'] and ok['ok'] is not False


@pytest.mark.asyncio
async def test_noop_edits_are_skipped_and_reported_the_rest_applies(rt):
    await create(rt)
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'let a = 1;','new':'let a = 1;'},{'old':'let a = 1;','new':'let a = 3;'}]})
    assert r['replaced']==[0,1] and r['skipped']['edits']==[0]
    assert disk(rt,'game.js').startswith('let a = 3;\n')


@pytest.mark.asyncio
async def test_trimmed_unique_match_applies_and_keeps_file_whitespace(rt):
    await create(rt,content='function f() {\n    return 1;\n}\n')
    r=await rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'\treturn 1;\n','new':'\treturn 5;\n'}]})
    assert r['replaced']==[1]
    assert disk(rt,'game.js')=='function f() {\n    return 5;\n}\n'


@pytest.mark.asyncio
async def test_trimmed_match_that_is_ambiguous_is_still_refused(rt):
    await create(rt,content='x = 1;\nx = 1;\n')
    await expect(rt['call']({'action':'edit','path':'src/game.js','edits':[{'old':'  x = 1;','new':'  x = 2;'}]}),422)
    assert disk(rt,'game.js')=='x = 1;\nx = 1;\n'


@pytest.mark.asyncio
@pytest.mark.parametrize('payload',[{},None,''])
async def test_empty_payload_is_payload_missing(rt,payload):
    d=await expect(rt['call'](payload),400,'payload_missing')
    assert 'action' in d['message'] and not rt['calls']


def test_previewable_only_for_clean_performance_limited_pages():
    from app.convergence import previewable
    view={'page_errors':[],'failed_requests':[],'status':200,'blank':False}
    ok={'source_unchanged':True,'manifest':{'index.html':'h'},'report':{'execution_ok':True,'performance_limited':True,
        'validation':{'status':'unavailable'},'viewports':[view]}}
    assert previewable(ok)
    assert not previewable({**ok,'source_unchanged':False})
    assert not previewable({**ok,'report':{**ok['report'],'viewports':[{**view,'page_errors':['boom']}]}})
    assert not previewable({**ok,'report':{**ok['report'],'viewports':[{**view,'blank':True}]}})
    assert not previewable({**ok,'report':{**ok['report'],'performance_limited':False}})
    assert not previewable({**ok,'report':{**ok['report'],'validation':{'status':'failed'}}})
