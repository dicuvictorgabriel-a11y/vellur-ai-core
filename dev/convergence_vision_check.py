"""Actual n8n workflow -> scoped runtime -> installed Godot/browser integration test.

Creates an authenticated deterministic harness (no AI). Prints sanitized evidence only.
Capability URLs remain in the private VPS receipt for browser verification.
"""
import json
from pathlib import Path
import sys
import urllib.request

sys.path.insert(0,'/opt/nova-synapse');from n8n_api import api
root=Path('/opt/nova-convergence');private=json.loads((root/'private.json').read_text());identity=json.loads((root/'vision-identity.json').read_text())
state=root/'vision-test-harness.json'
if not state.exists():
    nodes=[
        {'id':'start','name':'Authenticated integration check','type':'n8n-nodes-base.webhook','typeVersion':2.1,'position':[0,0],
         'parameters':{'httpMethod':'POST','path':'convergence/vision-runtime-check','authentication':'headerAuth','responseMode':'responseNode','options':{}},
         'credentials':{'httpHeaderAuth':{'id':'5MHOa2qv8V2zoGMA','name':'CONVERGENCE experimental executor'}}},
        {'id':'invoke','name':'Invoke approved VISION workflow','type':'n8n-nodes-base.executeWorkflow','typeVersion':1.3,'position':[300,0],
         'parameters':{'source':'database','workflowId':{'__rl':True,'value':identity['workflow_id'],'mode':'id'},'mode':'once',
            'workflowInputs':{'mappingMode':'defineBelow','value':{'payload':'={{ JSON.stringify($json.body.payload) }}'},'matchingColumns':[],
              'schema':[{'id':'payload','displayName':'payload','required':False,'defaultMatch':False,'display':True,'canBeUsedToMatch':True,'type':'string','removed':False}],
              'attemptToConvertTypes':False,'convertFieldsToString':False},'options':{'waitForSubWorkflow':True}}},
        {'id':'return','name':'Actual runtime receipt','type':'n8n-nodes-base.respondToWebhook','typeVersion':1.4,'position':[600,0],
         'parameters':{'respondWith':'json','responseBody':'={{ $json }}','options':{}}},
    ]
    w=api('POST','workflows',{'name':'PROJECT VISION · Runtime integration checks','nodes':nodes,
        'connections':{nodes[i]['name']:{'main':[[{'node':nodes[i+1]['name'],'type':'main','index':0}]]} for i in range(2)},
        'settings':{'executionOrder':'v1','saveExecutionProgress':True,'executionTimeout':180,'saveDataSuccessExecution':'all','saveDataErrorExecution':'all'}})
    live=api('POST','workflows/'+w['id']+'/activate',{'versionId':w['versionId']})
    state.write_text(json.dumps({'workflow_id':w['id'],'version':live['activeVersionId']}));state.chmod(0o600)

def call(payload):
    req=urllib.request.Request('http://127.0.0.1:5678/webhook/convergence/vision-runtime-check',data=json.dumps({'payload':payload}).encode(),
        headers={'X-Convergence-Key':private['tool_key'],'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=170) as response:
        raw=response.read()
        if not raw:raise RuntimeError('Empty n8n response; inspect actual execution errors')
        result=json.loads(raw)
    if not result.get('ok'):raise RuntimeError('Runtime check failed: '+json.dumps({k:v for k,v in result.items() if k not in ('preview_url','screenshot_url','artifacts')}))
    return result

def write(path,content):
    # This fixture is idempotently editable only after reading its current hash.
    files=call({'action':'list'}).get('files',[])
    payload={'action':'write','path':path,'content':content}
    if path in files:payload['expected_sha256']=call({'action':'read','path':path})['sha256']
    return call(payload)

if len(sys.argv)>1:
    action=sys.argv[1]
    result=call({'action':action})
    if action=='verify':
        (root/'vision-preview-receipt.json').write_text(json.dumps(result));(root/'vision-preview-receipt.json').chmod(0o600)
        print(json.dumps({'ok':result['ok'],'verified':result.get('verification',{}).get('verified'),'operation_id':result['operation_id'],
            'project_id':result['project_id'],'preview_created':bool(result.get('preview_url')),'browser':result.get('verification',{}).get('report',{})}))
    else:print(json.dumps(result))
    raise SystemExit()

evidence={'project_id':identity['project_id'],'workflow_id':identity['workflow_id'],'checks':{}}
info=call({'action':'godot_info'});evidence['godot_version']=info.get('output','').strip();evidence['checks']['godot_available']=info['exit_code']==0
project='''config_version=5
[application]
config/name="PROJECT VISION runtime acceptance"
run/main_scene="res://main.tscn"
[display]
window/size/viewport_width=390
window/size/viewport_height=844
window/stretch/mode="canvas_items"
[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
environment/defaults/default_clear_color=Color(0.035,0.043,0.08,1)
'''
scene='''[gd_scene load_steps=2 format=3]
[ext_resource type="Script" path="res://main.gd" id="1"]
[node name="VisionGame" type="Node2D"]
script = ExtResource("1")
'''
script='''extends Node2D
var score: int = 0
var button: Button
func _ready() -> void:
    button = Button.new()
    button.position = Vector2(60,300)
    button.size = Vector2(270,80)
    button.text = "TAP TO SCORE: 0"
    button.pressed.connect(_score)
    add_child(button)
    if OS.has_feature("web"):
        var document = JavaScriptBridge.get_interface("document")
        document.body.setAttribute("data-vision-ready","1")
        document.body.setAttribute("data-vision-score","0")
    queue_redraw()
func _score() -> void:
    score += 1
    button.text = "TAP TO SCORE: %d" % score
    if OS.has_feature("web"):
        JavaScriptBridge.get_interface("document").body.setAttribute("data-vision-score",str(score))
    queue_redraw()
func _draw() -> void:
    draw_circle(Vector2(195,180),60,Color(0.35,0.85,0.65))
    draw_circle(Vector2(195+score*12,470),28,Color(0.7,0.4,0.95))
'''
preset='''[preset.0]
name="Web"
platform="Web"
runnable=true
export_filter="all_resources"
include_filter=""
exclude_filter=""
[preset.0.options]
variant/thread_support=false
variant/extensions_support=false
html/export_icon=false
progressive_web_app/enabled=false
'''
for path,content in [('project.godot',project),('main.tscn',scene),('main.gd',script),('export_presets.cfg',preset)]:
    result=write(path,content);evidence['checks']['write_'+path]=bool(result.get('sha256'))
    read=call({'action':'read','path':path});evidence['checks']['read_'+path]=read.get('content')==content
for action in ['godot_import','godot_run','godot_export']:
    result=call({'action':action});evidence['checks'][action]=result['exit_code']==0
    print(json.dumps({'completed':action,'exit_code':result['exit_code'],'output':result.get('output','')[-1800:]}),flush=True)
evidence['passed']=all(evidence['checks'].values())
(root/'vision-engine-evidence.json').write_text(json.dumps(evidence,indent=2));print(json.dumps(evidence))
