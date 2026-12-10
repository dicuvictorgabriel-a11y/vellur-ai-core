"""NOVA-0080 regressions. Owner transcript subset plus controlled real Chromium behavior; no paid models."""
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest
from app import quality as qa
from tests.test_quality import rn, make_task
from tests.test_operability import serve
from tests.test_agent import agents

ROOT=Path(__file__).resolve().parents[2]
CHECK=ROOT/'agent/nova-browser-check'
CLEANUP='ERROR: 3 resources still in use at exit (run with --verbose for details).'


def test_mayhem_cleanup_is_not_a_failed_assertion_but_parse_and_runtime_errors_remain_failures(rn):
    report=rn.godot_result({'exit':0,'output':'nova-tests: 18 checks passed\n'+CLEANUP})
    assert report['exit']==0 and report['warnings']==[CLEANUP]
    for error in ('SCRIPT ERROR: Parse Error: Identifier "main_mat" not declared', 'ERROR: Failed to load script', 'ERROR: Assertion failed'):
        report=rn.godot_result({'exit':0,'output':CLEANUP,'diagnostics':[error]})
        assert report['exit']==1 and report['product_errors']==[error]
    assert rn.godot_result({'exit':1,'output':CLEANUP})['exit']==1
    verdict=qa.judge({'criteria':[],'needs':{}},{},{'tests':{'ran':True,'exit':0,'command':'godot','warnings':[CLEANUP]}},'COMPLETE')
    assert verdict['execution_decision']=='deliver'
    strict=qa.judge({'criteria':[{'id':'C1','text':'zero resource leaks','level':'mandatory','needs':[]}],'needs':{}},{},
        {'tests':{'ran':True,'exit':0,'command':'godot','warnings':[CLEANUP]}},'COMPLETE')
    assert 'test_cleanup' in strict['failed']


def test_sparse_883_ms_interval_is_limited_and_webkit_alone_is_not_software():
    code='const c=require(process.argv[1]); console.log(JSON.stringify([c.frameLimited({frames:2,sparse:true,p50_ms:120,p95_ms:883}),c.frameLimited({frames:1,sparse:true,p50_ms:null}),c.frameLimited({frames:45,sparse:false,p50_ms:16,p95_ms:21})]));'
    got=subprocess.check_output(['node','-e',code,str(CHECK)],text=True)
    assert json.loads(got)==[True,True,False]


def test_mayhem_six_unavailable_reports_reuse_one_run_without_accepting_gameplay(rn,tmp_path,monkeypatch):
    task=make_task(rn,tmp_path,{'index.html':'<html>game</html>'})
    calls=[]
    def run(*a,**k):
        calls.append(a)
        facts={'ok':True,'execution_ok':True,'profile':'game','viewports':[
            {'name':n,'status':200,'page_errors':[],'gameplay':{'entry':'title','status':'unavailable','reason':'gameplay state did not become visible'}}
            for n in ('desktop','mobile','laptop','tablet','mobile-landscape','narrow')]}
        return SimpleNamespace(stdout=json.dumps(facts).encode(),stderr=b'',returncode=0)
    monkeypatch.setattr(rn,'browser_exe',lambda:'/test/chrome')
    monkeypatch.setattr(rn,'_run_group',run)
    spec={'browser':True,'operability':{'gameplay':True,'matrix':'full'}}
    first=rn.browser_facts(1,task,spec,os.environ.copy())
    for _ in range(5):
        last=rn.browser_facts(1,task,spec,os.environ.copy())
    assert len(calls)==1 and last['diagnostic_reused'] and last['unavailable'] and not last['ok']
    assert first['ran']  # completed verifier evidence is retained, not confused with successful gameplay
    data=qa.judge({'criteria':[],'needs':{'browser':True}}, {}, {'browser':first}, 'COMPLETE')
    assert data['delivery']=='unverified' and not data['correctable']
    assert data['execution_decision']=='deliver_with_limitations'
    rn.browser_facts(1,task,{**spec,'force_browser':True},os.environ.copy())
    assert len(calls)==2
    Path(task['dir'],'repo/index.html').write_text('<html>actual fix</html>')
    rn.browser_facts(1,task,spec,os.environ.copy())
    assert len(calls)==3


def test_installed_infrastructure_inspections_route_to_evidence_but_product_work_and_maintenance_do_not(rn,tmp_path):
    task=make_task(rn,tmp_path,{'index.html':'<html>game</html>'})
    rn.record_verification_limit(task,{'reason':'locator unavailable','classification':'verification_unavailable'})
    commands=["sed -n '405,452p' /usr/local/bin/nova-browser-check",
              "grep -n -A10 'def node_path' /usr/local/bin/vellur-runner.py | head -40",
              "cat /usr/local/bin/nova-godot4"]
    for cmd in commands:
        route=rn.execution_route(task,'bash',{'command':cmd})
        assert route['action']=='reuse'
        assert json.loads(Path(route['path']).read_text())['acceptance']=='unverified'
    assert task['execution']['infrastructure_inspections_reused']==3
    for cmd in ('python3 /work/t80/tmp/play.py','npm test',"sed -i s/a/b/ /usr/local/bin/nova-browser-check",'cat index.html',
                "sed -n '1,4w output.txt' /usr/local/bin/nova-browser-check"):
        assert rn.execution_route(task,'bash',{'command':cmd})['action']=='continue'
    task['meta']={'verification_policy':{'infrastructure':True}}
    assert rn.execution_route(task,'bash',{'command':commands[0]})['action']=='continue'
    task['meta']={}
    Path(task['dir'],'repo/index.html').write_text('changed')
    assert rn.execution_route(task,'bash',{'command':commands[0]})['action']=='continue'


def test_apple_hardware_is_not_silently_put_in_software_quality_tier(rn,tmp_path):
    task=make_task(rn,tmp_path,{'main.gd':'var software = false'})
    args={'filePath':str(Path(task['dir'],'repo/main.gd')),'oldString':'var software = false',
          'newString':'var software = renderer.contains("webkit") or renderer.contains("swiftshader")'}
    assert rn.execution_route(task,'edit',args)['action']=='reject'
    args['newString']='var software = renderer.contains("swiftshader") or renderer.contains("llvmpipe")'
    assert rn.execution_route(task,'edit',args)['action']=='continue'
    args['newString']='const software = /swiftshader|llvmpipe/.test(renderer); const webkit = /webkit/.test(userAgent);'
    assert rn.execution_route(task,'edit',args)['action']=='continue'


def test_custom_diagnostic_scripts_are_classified_by_content_not_temporary_name(rn,tmp_path):
    task=make_task(rn,tmp_path,{'index.html':'scene'})
    for i in range(3):
        file=Path(rn.task_tmp(task),f'x{i}.js')
        file.write_text('const {chromium}=require("playwright-core"); const sample="requestAnimationFrame performance.now fps";')
        rn.note_check(task,{'type':'tool_use','part':{'tool':'bash','state':{'status':'completed',
            'input':{'command':f'node {file}'},'metadata':{'exit':0},'output':'same facts','time':{'start':100,'end':200}}}})
    assert task['execution']['equivalent_checks']==2 and task['execution']['verification_ms']==300
    assert all(c['family']=='browser-diagnostic' for c in task['checks'])


def browser_case(rn,tmp_path,html,matrix=False,checker=CHECK):
    if not rn.browser_exe() or not Path(rn.node_path(),'playwright-core').exists():
        pytest.skip('requires installed Chromium and Playwright')
    task=make_task(rn,tmp_path,{'index.html':html})
    server=serve(Path(task['dir'],'repo'))
    opts={'url':f'http://127.0.0.1:{server.server_port}/','exe':rn.browser_exe(),'outdir':str(tmp_path),'prefix':'adaptive',
          'wait_ms':50,'gameplay':True,'viewports':rn.browser_matrix('full' if matrix else 'baseline',responsive=matrix)}
    start=time.monotonic()
    try:
        result=subprocess.run([str(checker),json.dumps(opts)],env=dict(os.environ,NODE_PATH=rn.node_path()),capture_output=True,timeout=45)
        data=json.loads(result.stdout)
        assert data.get('execution_ok', data.get('ok')), (data,result.stderr)
        return data,time.monotonic()-start,result.returncode
    finally:
        server.shutdown();server.server_close()


HTML='''<style>body{margin:0}canvas{position:fixed;inset:0;width:100%;height:100%}#title{position:fixed;inset:0;background:#234;z-index:2;display:grid;place-items:center}
#play{padding:40px;background:orange;cursor:pointer;animation:jitter .05s infinite alternate}@keyframes jitter{from{transform:translateX(-1px)}to{transform:translateX(1px)}}</style>
<body><div id="state" data-nova-state="title" style="display:contents"><canvas width="640" height="480"></canvas><div id="title"><div data-nova-start id="play">PLAY</div></div></div>
<script>const c=document.querySelector('canvas'),g=c.getContext('2d');g.fillStyle='orange';g.fillRect(0,0,640,480);
document.querySelector('#play').onclick=()=>{document.querySelector('#state').dataset.novaState='gameplay';document.querySelector('#title').remove()};</script>'''


def test_real_chromium_locator_failure_uses_native_input_and_observes_gameplay(rn,tmp_path):
    data,elapsed,code=browser_case(rn,tmp_path,HTML)
    assert code==0 and data['ok']
    gameplay=data['viewports'][0]['gameplay']
    assert gameplay['status']=='passed' and gameplay['strategy']=='hit-tested pointer'
    assert not data['viewports'][0]['page_errors']
    print(json.dumps({'scenario':'native input recovery','seconds':round(elapsed,3),'viewports':len(data['viewports'])}))


def test_real_chromium_unavailable_prerequisite_stops_matrix_honestly(rn,tmp_path):
    html=HTML.replace('data-nova-start','data-unrelated').replace('id="play">PLAY','id="play">Unknown action')
    data,elapsed,code=browser_case(rn,tmp_path,html,matrix=True)
    assert code==2 and not data['ok'] and data['validation']['status']=='unavailable'
    assert len(data['coverage']['requested'])==6 and len(data['viewports'])==1
    assert data['viewports'][0]['gameplay']['status']=='unavailable'
    print(json.dumps({'scenario':'unavailable prerequisite','seconds':round(elapsed,3),'requested_viewports':6,'attempted_viewports':1}))


def test_real_product_noop_is_failed_not_hidden_as_infrastructure(rn,tmp_path):
    html=HTML.replace("document.querySelector('#state').dataset.novaState='gameplay';document.querySelector('#title').remove()",'void 0')
    data,_,code=browser_case(rn,tmp_path,html)
    assert code==1 and data['validation']['status']=='failed'
    assert data['viewports'][0]['gameplay']['cause']=='product'


def test_failure_attribution_keeps_mixed_product_defects_actionable():
    br={'ran':True,'unavailable':True,'profile':'game','viewports':[{'name':'desktop','status':200,
        'screenshot':'scene.png','page_errors':['TypeError: real product crash'],
        'gameplay':{'status':'unavailable','reason':'probe failed'}}]}
    result=qa.judge({'criteria':[],'needs':{'browser':True}},{},{'browser':br},'COMPLETE')
    assert result['delivery']=='failed' and result['correctable']
    assert result['execution_decision']=='refine_product'
    assert result['maintenance_findings']


def test_native_hook_rewrites_only_routed_readonly_work_and_rejects_bad_renderer_edit(tmp_path):
    plugin=(ROOT/'agent/tools/critic-lifecycle.mjs').as_uri()
    script=tmp_path/'route.mjs'
    script.write_text('''
import plugin from "'''+plugin+'''";
globalThis.fetch=async (url, opts)=>({ok:true,json:async()=>JSON.parse(opts.body).tool==='edit'?
 {action:'reject',reason:'WebKit is not software'}:{action:'reuse',path:'/tmp/known evidence.json'}});
const h=await plugin({directory:'/tmp'}), bash={args:{command:"sed -n '405,452p' /usr/local/bin/nova-browser-check"}}, read={args:{filePath:'/usr/local/bin/nova-godot4',offset:400}};
await h['tool.execute.before']({tool:'bash'},bash);
await h['tool.execute.before']({tool:'read'},read);
let blocked=false;try{await h['tool.execute.before']({tool:'edit'},{args:{filePath:'/tmp/game.js',newString:'const software = renderer.includes("webkit")'}})}catch{blocked=true}
console.log(JSON.stringify({bash:bash.args,read:read.args,blocked}));
''')
    data=json.loads(subprocess.check_output(['node',str(script)],text=True))
    assert data['bash']['command']=="cat -- '/tmp/known evidence.json'"
    assert data['read']['filePath']=='/tmp/known evidence.json' and data['read']['offset']==0
    assert data['blocked']



def test_identical_unavailable_case_before_and_after(rn,tmp_path):
    previous=os.environ.get('NOVA_BASELINE_CHECKER')
    if not previous:
        pytest.skip('set NOVA_BASELINE_CHECKER for the reproducible baseline comparison')
    html=HTML.replace('data-nova-start','data-unrelated').replace('id="play">PLAY','id="play">Unknown action')
    before,before_seconds,_=browser_case(rn,tmp_path/'before',html,matrix=True,checker=Path(previous))
    after,after_seconds,_=browser_case(rn,tmp_path/'after',html,matrix=True)
    assert before['ok'] and all(v['gameplay']['status']=='unavailable' for v in before['viewports'])
    assert not after['ok'] and after['validation']['status']=='unavailable'
    assert len(before['viewports'])==6 and len(after['viewports'])==1
    print(json.dumps({'scenario':'same unavailable-prerequisite scene','baseline':'f046bc8',
        'before_seconds':round(before_seconds,3),'after_seconds':round(after_seconds,3),
        'before_viewports':6,'after_viewports':1,'source_visual_changes':0}))


def test_refinements_without_new_check_outcomes_are_measured_not_arbitrarily_stopped(rn,tmp_path):
    task=make_task(rn,tmp_path,{'index.html':'scene'})
    def check():
        rn.note_check(task,{'type':'tool_use','part':{'tool':'bash','state':{'status':'completed',
            'input':{'command':'node --check index.js'},'metadata':{'exit':0},'output':'passed'}}})
    check()
    for i in range(4):
        Path(task['dir'],'repo/index.html').write_text(f'style revision {i}')
        rn.note_check(task,{'type':'tool_use','part':{'tool':'edit','state':{'status':'completed','input':{}}}})
        check()
    assert task['execution']['edits_since_new_evidence']==4
    assert task['execution']['unchanged_evidence_checks']==4
    assert not task.get('cancel')  # meaningful aesthetic progress cannot be inferred from check output alone


async def test_verifier_exit_two_is_not_confused_with_pytest_collection_failure(agents):
    from tests.test_agent import _bash, wait_final
    _,_,manager,_,_,_=agents()
    tid=(await manager.create('Change a label','vellur-coder'))['id']
    await wait_final(manager,tid)
    _bash(manager,tid,8,'cd /work/t80/repo && nova-godot4 verify .',exit_code=2)
    manager._ev(tid,8,'text',text='STATUS: COMPLETE')
    report=manager._report(tid,8,'done','',[],0)
    assert report['outcome']=='unverified' and report['verification_limited']
    _bash(manager,tid,9,'pytest -q',exit_code=2)
    manager._ev(tid,9,'text',text='STATUS: COMPLETE')
    assert manager._report(tid,9,'done','',[],0)['outcome']=='needs_attention'
    _bash(manager,tid,10,'nova-godot4 verify .',exit_code=2)
    manager._ev(tid,10,'text',text='Missing original assets. STATUS: BLOCKED')
    assert manager._report(tid,10,'done','',[],0)['outcome']=='blocked'


def test_development_success_reuses_evidence_but_final_acceptance_reruns_independently(rn,tmp_path,monkeypatch):
    task=make_task(rn,tmp_path,{'index.html':'<html>ready</html>'})
    calls=[]
    monkeypatch.setattr(rn,'browser_exe',lambda:'/test/chrome')
    def run(*a,**k):
        calls.append(a)
        return SimpleNamespace(stdout=b'{"ok":true,"execution_ok":true,"viewports":[]}',stderr=b'',returncode=0)
    monkeypatch.setattr(rn,'_run_group',run)
    spec={'browser':True,'phase':'development'}
    rn.browser_facts(1,task,spec,os.environ.copy())
    assert rn.browser_facts(1,task,spec,os.environ.copy())['diagnostic_reused']
    assert len(calls)==1
    rn.browser_facts(1,task,{'browser':True},os.environ.copy())
    assert len(calls)==2  # untrusted development cache never passes an independent acceptance gate


def test_successful_forced_recovery_clears_stale_outage_and_negative_cache(rn,tmp_path,monkeypatch):
    task=make_task(rn,tmp_path,{'index.html':'<html>ready</html>'})
    monkeypatch.setattr(rn,'browser_exe',lambda:'/test/chrome')
    healthy=False
    def run(*a,**k):
        data={'ok':healthy,'execution_ok':healthy,'viewports':[]}
        return SimpleNamespace(stdout=json.dumps(data).encode(),stderr=b'',returncode=0)
    monkeypatch.setattr(rn,'_run_group',run)
    rn.browser_facts(1,task,{'browser':True},os.environ.copy())
    note=Path(task['dir'],'home/verification-alternative.json')
    assert note.exists()
    healthy=True
    rn.browser_facts(1,task,{'browser':True,'force_browser':True},os.environ.copy())
    assert not note.exists()
    assert not Path(task['dir'],'browser-diagnostics.json').exists()


def test_checker_summary_keeps_unavailable_and_failed_nested_checks_distinct():
    code='const c=require(process.argv[1]); console.log(JSON.stringify(c.validationStates({status:200,gameplay:{status:"passed",visual:{status:"unavailable"}},mobile_gameplay:{status:"failed"},warning:{status:"warning"}})));'
    data=json.loads(subprocess.check_output(['node','-e',code,str(CHECK)],text=True))
    assert data==['passed','unavailable','failed','warning']


def test_shell_written_renderer_regression_is_caught_independently_at_acceptance(rn,tmp_path):
    task=make_task(rn,tmp_path,{'scripts/Palette.gd':'var low_quality = renderer.contains("webkit")'})
    repo=Path(task['dir'],'repo')
    policy=rn.rendering_policy_facts(str(repo))
    assert policy['status']=='failed' and policy['findings'][0]['file']=='scripts/Palette.gd'
    verdict=qa.judge({'criteria':[],'needs':{}},{},{'rendering_policy':policy},'COMPLETE')
    assert verdict['execution_decision']=='refine_product' and 'renderer_classification' in verdict['failed']
    (repo/'scripts/Palette.gd').write_text('var low_quality = renderer.contains("swiftshader")')
    assert rn.rendering_policy_facts(str(repo))['status']=='passed'
