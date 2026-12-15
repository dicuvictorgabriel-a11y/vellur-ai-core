"""Revocable n8n workflow principals over the existing project executor, not an AI engine.

A principal's key is kept in an n8n credential. Each call also proves an executing,
owner-approved workflow/version through n8n's API. Missing native-agent metadata is
never filled in or trusted from a model. Legacy native authorization remains separate.

Workspaces (policy 2): every approved native agent gets its own executor projects,
named by the agent and owned by the agent identity n8n reports, never by model
arguments. The executor already gives each project its own directory and uid, so
provisioning is a database row; no directory or permission is changed by hand.
Workflow service-principal calls keep the scope's fixed project.
"""
import asyncio
from collections import OrderedDict
import contextlib
import hashlib
import math
import hmac
import json
from pathlib import PurePosixPath
import re
import time
import httpx
from .convergence_library import ACTIONS as LIBRARY_ACTIONS, FIELDS as LIBRARY_FIELDS

from fastapi import Depends, HTTPException, Request
from .convergence import digest, PREFIX, TERMINAL

POLICY=1
OPERATIONS={'read','list','write','edit','godot_info','godot_import','godot_run','godot_export','verify','status','projects','project_create','run'} | LIBRARY_ACTIONS
WORKSPACE=re.compile(r'[a-z0-9][a-z0-9-]{1,39}')
MAX_WORKSPACES=32
# Hourly caps per caller, in two buckets so observing never competes with work:
# status/list/read cannot be starved by builds, and cannot exhaust the work budget.
READ_ONLY={'status','projects','read','list','godot_info','library_status','deps_list','github_inspect'}
HOURLY={'observe':600,'work':120}
BUSY_WAIT=20  # seconds a call waits for the caller's previous operation before 429
# Diagnostic scenes may be run (godot_run scene=...) but never shipped as the main scene.
DIAGNOSTIC_SCENE=re.compile(r'(?:^|/)(?:probe|smoke|diag|debug)[^/]*\.t?scn$',re.I)
# Export into a hidden staging folder, promote to the preview root only when the export is
# clean and complete: a failed or partial export never replaces the last working build.
EXPORT_SCRIPT=r'''
import json,os,pathlib,re,shutil,subprocess,sys
root=pathlib.Path('.')
text=(root/'project.godot').read_text()
m=re.search(r'(?m)^run/main_scene\s*=\s*"([^"]*)"',text)
main=m[1] if m else ''
if not main:print('EXPORT REFUSED: project.godot has no run/main_scene');sys.exit(4)
if re.search(PATTERN,main,re.I):print('EXPORT REFUSED: the main scene '+main+' is a diagnostic scene. Restore the real main scene; run tests with godot_run and "scene".');sys.exit(4)
if not (root/main.replace('res://','',1)).is_file():print('EXPORT REFUSED: the main scene '+main+' does not exist');sys.exit(4)
stage=root/'.nova'/'export-staging'
shutil.rmtree(stage,ignore_errors=True);stage.mkdir(parents=True)
r=subprocess.run(['nova-godot4','--headless','--path','.','--export-release','Web',str(stage/'index.html')],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
print(r.stdout[-120000:])
if r.returncode or 'ERROR:' in r.stdout:print('EXPORT NOT PROMOTED: the last working build is unchanged.');sys.exit(r.returncode or 5)
missing=[n for n in ('index.html','index.js','index.wasm','index.pck') if not (stage/n).is_file()]
if missing:print('EXPORT NOT PROMOTED: missing '+', '.join(missing)+'; the last working build is unchanged.');sys.exit(6)
done=[]
for f in sorted(stage.iterdir()):
    if f.is_file():os.replace(f,root/f.name);done.append(f.name)
print(json.dumps({'promoted':done,'main_scene':main}))
'''.replace('PATTERN',repr(DIAGNOSTIC_SCENE.pattern))
# Executor connection failures that never delivered the request are safe to repeat.
UNDELIVERED=(httpx.ConnectError,httpx.ConnectTimeout)
DROPPED=(httpx.RemoteProtocolError,httpx.ReadError)
# Deterministic programs inside the project's uid sandbox (no egress, no host files,
# no credentials). npm is limited to scripts the project itself declares.
RUN_PROGRAMS={'node','python3','npm'}
NPM_COMMANDS={'test','run','run-script'}
CONTRACT={
    'project':'optional workspace name ([a-z0-9-], 2-40 chars) on any operation; omitted means your main workspace',
    'project_create':{'action':'project_create','project':'orbit'},
    'projects':{'action':'projects'},
    'write':{'action':'write','project':'orbit','path':'src/app.js','content':'...'},
    'edit':{'action':'edit','project':'orbit','path':'src/app.js','edits':[{'old':'exact unique text','new':'replacement'}]},
    'read':{'action':'read','project':'orbit','path':'src/app.js'},
    'list':{'action':'list','project':'orbit'},
    'run':{'action':'run','project':'orbit','argv':['node','--test'],'timeout':60},
    'verify':{'action':'verify','project':'orbit'},
    'notes':['Workspaces are created for you: project_create, or the first write to a new name.',
        'Existing files: edit (exact text replacement) or write. expected_sha256 is optional when the file is unchanged since your own last read/write/edit of it.',
        'run accepts node, python3 and npm test/run <script>; no network, no deletion, max 120 s.',
        'godot_run runs the main scene, or a test scene with {"scene":"res://tests/x.tscn","frames":600}; never change run/main_scene to test.',
        'godot_export refuses a diagnostic main scene and replaces the preview build only when the export is clean.',
        'A 429 carries retry_after_s: wait that long; status/list/read have their own larger budget.',
        'verify needs index.html at the workspace root and returns preview_url when the browser gate passes.'],
}


def project_path(value):
    if not isinstance(value,str) or not value or len(value)>240 or '\\' in value or ':' in value or any(ord(c)<32 for c in value):
        raise HTTPException(400,'invalid project path')
    path=PurePosixPath(value)
    if not path.parts or path.is_absolute() or any(p in ('.','..') or p.startswith('.') for p in path.parts):
        raise HTTPException(403,'path is outside the approved source area')
    return str(path)

MAX_EDITS=50
KNOWN_HASHES=4096


def edit_error(status,code,**fields):
    return HTTPException(status,{'code':code,**fields})


async def read_failure(worker,base,path):
    """Why a read was refused, in terms the agent can act on (the executor only says it refused)."""
    if PurePosixPath(path).parts[0]=='deps':
        return HTTPException(400,{'code':'read_library_path','path':path,
            'message':'deps/ holds the dependency library (added with deps_add) that the browser loads from ./deps/; '
                      'it is not part of the workspace and cannot be read. Use deps_list for names and versions; nothing was read.'})
    try:files=[f for f in (await worker({**base,'action':'list'})).get('files',[]) if not any(p.startswith('.') for p in PurePosixPath(f).parts)]
    except httpx.HTTPStatusError:files=None
    if files is not None and path not in files:
        return HTTPException(404,{'code':'read_no_file','path':path,'files':sorted(files)[:80],'files_total':len(files),
            'message':'File does not exist in this workspace; nothing was read. Create it with write, or read one of files.'})
    return HTTPException(400,{'code':'read_rejected','path':path,
        'message':'The file exists but cannot be read as text (over 1 MiB, binary or a symlink); nothing was read.'})


def edit_specs(value):
    """Validate the edits list before touching any file."""
    if not isinstance(value,list) or not 1<=len(value)<=MAX_EDITS:raise edit_error(400,'edit_invalid',reason=f'edits: a list of 1-{MAX_EDITS} {{old,new}} objects')
    out=[]
    for i,e in enumerate(value):
        if not isinstance(e,dict) or set(e)-{'old','new','all'}:raise edit_error(400,'edit_invalid',edit=i,reason='fields: old, new, optional all')
        old,new,every=e.get('old'),e.get('new'),e.get('all',False)
        if not isinstance(old,str) or not old:raise edit_error(400,'edit_invalid',edit=i,reason='old must be non-empty text; use write for new files')
        if not isinstance(new,str):raise edit_error(400,'edit_invalid',edit=i,reason='new must be text (empty deletes)')
        if type(every) is not bool:raise edit_error(400,'edit_invalid',edit=i,reason='all must be a boolean')
        out.append((old,new,every))
    if all(old==new for old,new,_ in out):raise edit_error(400,'edit_invalid',reason='every edit has old equal to new: nothing to change; nothing was written')
    return out


def line_of(text,offset):
    return text.count('\n',0,offset)+1


def apply_edits(text,specs):
    """All-or-nothing exact replacements, applied in order to an in-memory copy."""
    counts=[]
    for i,(old,new,every) in enumerate(specs):
        if old==new:
            counts.append(0);continue
        n=text.count(old)
        stripped=old.strip()
        if n==0 and stripped and stripped!=old and text.count(stripped)==1:
            # Same text apart from leading/trailing whitespace, found exactly once: replace the trimmed text and keep
            # the file's own surrounding whitespace (new is trimmed by the same amounts it differs from old).
            lead=old[:len(old)-len(old.lstrip())];trail=old[len(old.rstrip()):]
            body=new[len(lead):] if new.startswith(lead) else new.lstrip()
            body=body[:len(body)-len(trail)] if trail and body.endswith(trail) else body.rstrip() if trail else body
            text=text.replace(stripped,body,1);counts.append(1);continue
        if n==0:
            hint=None
            if False:pass
            else:
                first=next((l.strip() for l in old.split('\n') if l.strip()),'')
                lines=[k+1 for k,l in enumerate(text.split('\n')) if first and l.strip()==first][:5]
                if lines:hint=f'first line of old matches (ignoring indentation) at line(s) {lines}; copy the exact text from read'
            raise edit_error(422,'edit_no_match',edit=i,**({'hint':hint} if hint else {'hint':'read the file and copy the exact current text'}),message='Nothing was written.')
        if n>1 and not every:
            lines=[];start=0
            while len(lines)<10:
                k=text.find(old,start)
                if k<0:break
                lines.append(line_of(text,k));start=k+1
            raise edit_error(422,'edit_ambiguous',edit=i,matches=n,lines=lines,message='Add surrounding text to make old unique, or set all:true. Nothing was written.')
        text=text.replace(old,new) if every else text.replace(old,new,1)
        counts.append(n if every else 1)
    return text,counts


class ScopedRuntime:
    def __init__(self,service):
        self.service=service;self.db=service.db;self.locks={}
        # Last sha256 this controller returned to one caller/thread/workspace/path (memory only).
        self.known=OrderedDict()
        self.db.x('CREATE TABLE IF NOT EXISTS cv_runtime_scopes(id TEXT PRIMARY KEY,project INTEGER NOT NULL,secret_hash TEXT UNIQUE NOT NULL,workflow TEXT NOT NULL,workflow_version TEXT NOT NULL,agents TEXT NOT NULL,enabled INTEGER NOT NULL,expires REAL NOT NULL,policy INTEGER NOT NULL)')
        self.db.x('CREATE TABLE IF NOT EXISTS cv_scope_calls(scope TEXT NOT NULL,execution TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(scope,execution))')
        if 'kind' not in [c['name'] for c in self.db.all('PRAGMA table_info(cv_scope_calls)')]:
            self.db.x("ALTER TABLE cv_scope_calls ADD COLUMN kind TEXT NOT NULL DEFAULT 'work'")
        self.db.x('CREATE TABLE IF NOT EXISTS cv_scope_workspaces(scope TEXT NOT NULL,agent TEXT NOT NULL,name TEXT NOT NULL,project INTEGER UNIQUE NOT NULL,created REAL NOT NULL,PRIMARY KEY(scope,agent,name))')
        # Agents already approved before workspaces existed keep the scope project as "main".
        for row in self.db.all('SELECT id,project,agents FROM cv_runtime_scopes'):
            self.seed(row)

    def seed(self,scope):
        if self.db.one('SELECT name FROM cv_scope_workspaces WHERE scope=? LIMIT 1',(scope['id'],)):return
        if self.db.one('SELECT name FROM cv_scope_workspaces WHERE project=?',(scope['project'],)):return
        agents=json.loads(scope['agents'])
        if agents:
            self.db.x('INSERT OR IGNORE INTO cv_scope_workspaces VALUES(?,?,?,?,?)',(scope['id'],agents[0],'main',scope['project'],time.time()))

    def workspaces(self,scope,agent):
        return self.db.all('SELECT name,project FROM cv_scope_workspaces WHERE scope=? AND agent=? ORDER BY created',(scope['id'],agent))

    def workspace(self,scope,agent,name,create=False):
        """The executor project for (scope, native agent, name). Never another agent's."""
        if not agent:
            if name is not None:raise HTTPException(403,'named workspaces need a native agent identity')
            return scope['project'],None
        name='main' if name is None else name
        if not isinstance(name,str) or not WORKSPACE.fullmatch(name):raise HTTPException(400,'invalid workspace name: use 2-40 lowercase letters, digits or dashes')
        row=self.db.one('SELECT project FROM cv_scope_workspaces WHERE scope=? AND agent=? AND name=?',(scope['id'],agent,name))
        if row:return row['project'],name
        if not create:raise HTTPException(404,'unknown workspace '+name+'; create it with project_create or write a file to it')
        with self.db.transaction() as con:
            row=con.execute('SELECT project FROM cv_scope_workspaces WHERE scope=? AND agent=? AND name=?',(scope['id'],agent,name)).fetchone()
            if row:return row['project'],name
            count=con.execute('SELECT COUNT(*) AS n FROM cv_scope_workspaces WHERE scope=? AND agent=?',(scope['id'],agent)).fetchone()['n']
            if count>=MAX_WORKSPACES:raise HTTPException(413,'workspace limit: '+str(MAX_WORKSPACES)+' per agent; owner cleanup required')
            pid=con.execute('INSERT INTO cv_projects(name,created) VALUES(?,?)',('agent '+agent+' · '+name,time.time())).lastrowid
            con.execute('INSERT INTO cv_scope_workspaces VALUES(?,?,?,?,?)',(scope['id'],agent,name,pid,time.time()))
        self.service.event('scope:'+scope['id'],'workspace_provisioned',{'scope':scope['id'],'agent':agent,'workspace':name,'project':pid})
        return pid,name

    def context_for(self,row):
        # Correlation identifies a Lab lease, not a fixed-project permission grant.
        # Each consumer must still enforce its own project and native caller policy.
        if not row or row['agent_id']!=self.service.private.get('agent_id'):return None
        data='vision-lab-v1:'+digest({k:row[k] for k in ('id','project','agent_id','version','digest')})
        proof=hmac.new(self.service.private['tool_key'].encode(),data.encode(),hashlib.sha256).hexdigest()
        return row['id']+'.'+proof

    async def lab_parent(self,scope,parent,context):
        thread=parent.get('threadId')
        row=self.db.one('SELECT * FROM cv_runs WHERE thread=? ORDER BY created DESC LIMIT 1',(thread,)) if thread else None
        if context is not None:
            if not isinstance(context,str) or not re.fullmatch(r'[0-9a-f]{32}\.[0-9a-f]{64}',context):raise HTTPException(403,'invalid Lab correlation proof')
            candidate=self.db.one('SELECT * FROM cv_runs WHERE id=?',(context.split('.')[0],))
            expected=self.context_for(candidate) if candidate else None
            if not expected or not hmac.compare_digest(context,expected):raise HTTPException(403,'invalid Lab correlation proof')
            if row and row['id']!=candidate['id']:raise HTTPException(403,'Lab task/session mismatch')
            row=candidate
        if not row:return None
        if any(not isinstance(parent.get(k),str) or not parent[k] for k in ('agentId','threadId','runId','toolCallId')):
            raise HTTPException(403,'complete native provenance required for a Lab lease')
        prefix=row['agent_id']+':webhook:'
        if parent.get('integrationType')!='webhook' or not thread.startswith(prefix) or parent['agentId']!=row['agent_id']:
            raise HTTPException(403,'native session does not match the Lab lease')
        if row['project']!=scope['project'] or row['state']!='running':raise HTTPException(403,'Lab lease inactive or outside the VISION workspace')
        current=await self.service.n8n('GET','agents/'+row['agent_id'])
        if current.get('activeVersionId')!=row['version']:raise HTTPException(409,'published agent changed; Lab lease version differs')
        if row['thread'] and row['thread']!=thread:raise HTTPException(403,'Lab lease already bound to another native session')
        if not row['thread']:
            if context is None:raise HTTPException(400,'first Lab operation requires runtime_context from the request envelope')
            self.db.x("UPDATE cv_runs SET thread=?,conversation=? WHERE id=? AND thread IS NULL AND state='running'",(thread,thread[len(prefix):],row['id']))
        bound=self.service.get(row['id'])
        if bound['thread']!=thread or bound['state']!='running':raise HTTPException(403,'Lab lease is no longer active')
        return bound

    async def create(self,body):
        sid=body.get('id');pid=body.get('project');secret=body.get('secret_hash','')
        if not isinstance(sid,str) or not re.fullmatch(r'[a-z][a-z0-9-]{2,40}',sid):raise HTTPException(400,'invalid scope id')
        if type(pid) is not int or not self.db.one('SELECT id FROM cv_projects WHERE id=?',(pid,)):raise HTTPException(400,'unknown project')
        if not re.fullmatch(r'[0-9a-f]{64}',secret):raise HTTPException(400,'invalid key digest')
        workflow=await self.service.n8n('GET','workflows/'+str(body.get('workflow_id','')))
        if not workflow.get('activeVersionId') or workflow['activeVersionId']!=body.get('workflow_version'):raise HTTPException(409,'publish the approved wrapper version first')
        agents=body.get('agents',[])
        if not isinstance(agents,list) or not agents or any(not isinstance(a,str) for a in agents):raise HTTPException(400,'approved agents required')
        if self.db.one('SELECT id FROM cv_runtime_scopes WHERE id=? OR project=?',(sid,pid)):raise HTTPException(409,'scope/project already bound')
        self.db.x('INSERT INTO cv_runtime_scopes VALUES(?,?,?,?,?,?,1,?,?)',(sid,pid,secret,workflow['id'],workflow['activeVersionId'],json.dumps(agents),time.time()+30*86400,POLICY))
        self.seed({'id':sid,'project':pid,'agents':json.dumps(agents)})
        self.service.event('scope:'+sid,'scope_granted',{'scope':sid,'project':pid,'workflow':workflow['id'],'policy':POLICY})
        return {'id':sid,'project':pid,'policy':POLICY,'expires_in_days':30}

    async def revoke(self,sid):
        scope=self.db.one('SELECT * FROM cv_runtime_scopes WHERE id=?',(sid,))
        if not scope:raise HTTPException(404,'unknown runtime scope')
        self.db.x('UPDATE cv_runtime_scopes SET enabled=0 WHERE id=?',(sid,))
        projects=sorted({scope['project']}|{r['project'] for r in self.db.all('SELECT project FROM cv_scope_workspaces WHERE scope=?',(sid,))})
        for pid in projects:
            self.db.x('UPDATE cv_grants SET expires=0 WHERE project=?',(pid,))
            for r in self.db.all("SELECT id FROM cv_runs WHERE project=? AND (agent_id=? OR id IN (SELECT run FROM cv_tool_receipts WHERE key LIKE ?)) AND state NOT IN ('succeeded','unverified','failed','cancelled','interrupted')",(pid,'scope:'+sid,'scope:'+sid+':%')):
                await self.service.cancel(r['id'],'scope_revoked')
        self.service.event('scope:'+sid,'scope_revoked',{'scope':sid})
        return {'id':sid,'revoked':True}

    async def approve(self,sid,body):
        scope=self.db.one('SELECT * FROM cv_runtime_scopes WHERE id=?',(sid,))
        if not scope:raise HTTPException(404,'unknown runtime scope')
        workflow=await self.service.n8n('GET','workflows/'+scope['workflow'])
        version=body.get('workflow_version')
        if not version or workflow.get('activeVersionId')!=version:raise HTTPException(409,'explicit current published wrapper version required')
        self.db.x('UPDATE cv_runtime_scopes SET enabled=1,expires=?,workflow_version=? WHERE id=?',(time.time()+30*86400,version,sid))
        self.service.event('scope:'+sid,'scope_approved',{'scope':sid,'workflow_version':version,'policy':POLICY})
        return {'id':sid,'enabled':True,'workflow_version':version,'expires_in_days':30}

    async def grant_agent(self,sid,body):
        """Owner-only: let one more published native agent use this scope, in its own workspaces."""
        scope=self.db.one('SELECT * FROM cv_runtime_scopes WHERE id=?',(sid,))
        if not scope:raise HTTPException(404,'unknown runtime scope')
        agent_id=body.get('agent_id')
        if not isinstance(agent_id,str) or not re.fullmatch(r'[A-Za-z0-9]{8,64}',agent_id):raise HTTPException(400,'invalid agent id')
        try:agent=await self.service.n8n('GET','agents/'+agent_id)
        except httpx.HTTPStatusError:raise HTTPException(404,'agent not found in n8n') from None
        if not agent.get('activeVersionId'):raise HTTPException(409,'publish the agent first')
        agents=json.loads(scope['agents'])
        if agent_id not in agents:
            agents.append(agent_id)
            self.db.x('UPDATE cv_runtime_scopes SET agents=? WHERE id=?',(json.dumps(agents),sid))
        self.service.event('scope:'+sid,'scope_agent_granted',{'scope':sid,'agent':agent_id,'policy':POLICY})
        return {'id':sid,'agents':agents,'isolated_workspaces':True}

    async def identity(self,key,body):
        if not isinstance(key,str) or not 32<=len(key)<=128:raise HTTPException(401,'scoped credential required')
        scope=self.db.one('SELECT * FROM cv_runtime_scopes WHERE secret_hash=?',(hashlib.sha256(key.encode()).hexdigest(),))
        if not scope:raise HTTPException(401,'scoped credential refused')
        if not scope['enabled'] or scope['expires']<=time.time():raise HTTPException(403,'runtime scope revoked or expired')
        eid=body.get('execution_id')
        if not isinstance(eid,str) or not re.fullmatch(r'[0-9]{1,20}',eid):raise HTTPException(400,'trusted execution id required')
        execution=await self.service.n8n('GET','executions/'+eid+'?includeData=true')
        if execution.get('workflowId')!=scope['workflow']:raise HTTPException(403,'workflow is outside this scope')
        if execution.get('workflowVersionId')!=scope['workflow_version']:raise HTTPException(403,'wrapper version is not approved')
        if execution.get('status')!='running':raise HTTPException(403,'workflow execution is not active')
        parent=execution.get('data',{}).get('parentAgentRun') or {}
        if parent.get('agentId') and parent['agentId'] not in json.loads(scope['agents']):raise HTTPException(403,'native agent is outside this scope')
        return scope,eid,parent

    async def tool(self,key,body):
        scope,eid,parent=await self.identity(key,body)
        payload=body.get('payload')
        if payload is None or payload=={} or (isinstance(payload,str) and not payload.strip()):
            raise HTTPException(400,{'code':'payload_missing','message':'The tool call had no payload; nothing was executed. '
                'Send the operation as payload, for example {"action":"read","path":"index.html"}.'})
        if isinstance(payload,str):
            try:payload=json.loads(payload)
            except json.JSONDecodeError as e:
                raise HTTPException(400,{'code':'payload_not_json','at':e.pos,'line':e.lineno,'column':e.colno,'error':e.msg,
                    'message':'payload is not valid JSON. Send payload as an object, not a string; nothing was executed.'}) from None
        if not isinstance(payload,dict) or not isinstance(payload.get('action'),str):raise HTTPException(400,'payload must contain the operation directly, for example {"action":"status"}; do not wrap payload inside payload')
        if payload['action'] not in OPERATIONS:raise HTTPException(403,'operation is not preauthorized; use the existing owner-approved path')
        payload=dict(payload);context=payload.pop('lab_context',None)
        action=payload['action']
        name=payload.pop('project',None)
        if action=='project_create' and name is None:raise HTTPException(400,'project_create needs "project": a workspace name')
        allowed={'action'}|({'path','expected_sha256'} if action=='read' else {'path','content','expected_sha256'} if action=='write' else {'path','edits','expected_sha256'} if action=='edit' else {'argv','timeout'} if action=='run' else {'attach'} if action=='verify' else {'scene','frames'} if action=='godot_run' else LIBRARY_FIELDS.get(action,set()))
        if set(payload)-allowed:raise HTTPException(400,'unsupported operation fields')
        if action in ('read','write','edit'):payload={**payload,'path':project_path(payload.get('path'))}
        if action=='edit':edit_specs(payload.get('edits'))
        if action=='run':payload={**payload,'argv':run_argv(payload.get('argv')),'timeout':run_timeout(payload.get('timeout',60))}
        if action=='godot_run':
            if 'scene' in payload:payload={**payload,'scene':godot_scene(payload['scene'])}
            if 'frames' in payload and (type(payload['frames']) is not int or not 1<=payload['frames']<=3600):raise HTTPException(400,'frames must be 1-3600')
        if action=='verify' and 'attach' in payload and type(payload['attach']) is not bool:raise HTTPException(400,'attach must be a boolean')
        if action=='write':
            if not isinstance(payload.get('content'),str) or len(payload['content'].encode())>1024**2:raise HTTPException(413,'write limit: 1 MiB')
        if action in ('read','write','edit'):
            expected=payload.get('expected_sha256')
            if expected is not None and (not isinstance(expected,str) or not re.fullmatch(r'[0-9a-f]{64}',expected)):raise HTTPException(400,'invalid expected hash')
        agent=parent.get('agentId') or None
        # One operation at a time per caller identity; agents never wait on each other.
        caller=scope['id']+('#'+agent if agent else '')
        lock=self.locks.setdefault(caller,asyncio.Lock())
        # Wait briefly for the caller's previous operation instead of failing at once.
        deadline=time.monotonic()+BUSY_WAIT
        while lock.locked():
            if time.monotonic()>=deadline:
                raise HTTPException(429,{'code':'busy','message':'scope has an operation in progress','retry_after_s':5},headers={'Retry-After':'5'})
            await asyncio.sleep(.2)
        async with lock:
            # The main workspace is provisioned on first use; named ones on project_create or first write.
            pid,workspace=self.workspace(scope,agent,name,create=name is None or action in ('project_create','write'))
            if action=='project_create':
                self.service.event('scope:'+scope['id'],'workspace_ready',{'agent':agent,'workspace':workspace,'project':pid})
                return {'ok':True,'scope':scope['id'],'workspace':workspace,'project_id':pid,'workspaces':[w['name'] for w in self.workspaces(scope,agent)]}
            scope={**dict(scope),'project':pid}
            parent_run=await self.lab_parent(scope,parent,context)
            kind='observe' if action in READ_ONLY else 'work'
            window=time.time()-3600
            recent=self.db.one('SELECT COUNT(*) AS n,MIN(created) AS first FROM cv_scope_calls WHERE scope=? AND created>? AND kind=?',(caller,window,kind))
            old=self.db.one('SELECT execution FROM cv_scope_calls WHERE scope=? AND execution=?',(caller,eid))
            if not old and recent['n']>=HOURLY[kind]:
                wait=max(1,math.ceil(recent['first']+3600-time.time()))
                raise HTTPException(429,{'code':'quota_exhausted','bucket':kind,'limit':HOURLY[kind],'retry_after_s':wait,
                    'message':f'scope limit: {HOURLY[kind]} {kind} operations per hour; retry after {wait} s. Waiting costs nothing; do not retry sooner.'},
                    headers={'Retry-After':str(wait)})
            receipt_key='scope:'+scope['id']+':'+eid;checksum=digest({'operation':payload,'context':context})
            if parent_run:
                rid=parent_run['id']
            else:
                rid,fresh=self.service.admit({'project':scope['project'],'message':'VISION · '+action,'operation':payload},receipt_key,
                    {'id':'scope:'+scope['id'],'activeVersionId':'policy-'+str(scope['policy'])+':'+scope['workflow_version']})
                if not fresh:
                    row=self.service.get(rid)
                    if 'runtime_receipt' in row['result']:return row['result']['runtime_receipt']
                    raise HTTPException(409,'previous outcome is uncertain; reconcile before retry')
            with self.db.transaction() as con:
                prior=con.execute('SELECT * FROM cv_tool_receipts WHERE key=?',(receipt_key,)).fetchone()
                if prior:
                    if prior['run']!=rid or prior['digest']!=checksum:raise HTTPException(409,'scoped execution payload conflict')
                    if prior['state']=='done':return json.loads(prior['result'])
                    raise HTTPException(409,'previous outcome is uncertain; reconcile before retry')
                con.execute("INSERT INTO cv_tool_receipts(key,run,digest,state) VALUES(?,?,?,'executing')",(receipt_key,rid,checksum))
            self.db.x('INSERT OR IGNORE INTO cv_scope_calls(scope,execution,created,kind) VALUES(?,?,?,?)',(caller,eid,time.time(),kind))
            self.service.event(rid,'scoped_identity',{'scope':scope['id'],'execution_id':eid,'workflow':scope['workflow'],'native_agent':parent.get('agentId'),'policy':POLICY})
            try:
                if action in ('write','edit','run','godot_import','godot_run','godot_export'):
                    result=self.service.get(rid)['result']
                    for field in ('verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts'):result.pop(field,None)
                    self.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps(result),rid))
                for attempt in range(4):
                    try:
                        receipt=await self.operate(scope,rid,payload,agent=agent,workspace=workspace,thread=parent.get('threadId'),model=parent.get('novaScreenshotModel'))
                        break
                    except UNDELIVERED:
                        if attempt==3:raise
                    except DROPPED:
                        # A dropped answer is repeated only for operations without side effects.
                        if action not in READ_ONLY or attempt==3:raise
                    self.service.event(rid,'executor_retry',{'action':action,'attempt':attempt+1})
                    await asyncio.sleep(2**attempt)
                latest=self.db.one('SELECT enabled,expires FROM cv_runtime_scopes WHERE id=?',(scope['id'],))
                if not latest['enabled'] or latest['expires']<=time.time() or self.service.get(rid)['state'] in ('cancelled','interrupted'):raise HTTPException(403,'scope revoked or operation cancelled')
                if parent_run and self.service.get(rid)['state']!='running':raise HTTPException(403,'Lab lease is no longer active')
                ok=receipt.get('exit_code',0)==0 and not receipt.get('timed_out') and not receipt.get('quota_exceeded')
                if action.startswith('godot_') and 'ERROR:' in receipt.get('output',''):ok=False
                if action=='verify':ok=bool(receipt.get('verification',{}).get('verified'))
                receipt={**receipt,'ok':ok,'scope':scope['id'],'project_id':scope['project'],'operation_id':rid,**({'workspace':workspace} if workspace else {})}
                self.db.x("UPDATE cv_tool_receipts SET state='done',result=? WHERE key=?",(json.dumps(receipt),receipt_key))
                if not parent_run:
                    result={**self.service.get(rid)['result'],'runtime_receipt':receipt,'text':'VISION · '+action+(' passed' if ok else ' needs attention'),'approvals':[]}
                    self.db.x('UPDATE cv_runs SET state=?,result=?,updated=? WHERE id=?',('succeeded' if ok else 'failed',json.dumps(result),time.time(),rid))
                self.service.event(rid,'runtime',{'action':action,'path':payload.get('path'),'scope':scope['id']})
                return receipt
            except BaseException as error:
                if not parent_run:self.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=? AND state='running'",(time.time(),rid))
                self.service.event(rid,'failed',{'error':type(error).__name__})
                if isinstance(error,httpx.HTTPStatusError):
                    status=error.response.status_code
                    raise HTTPException(status if status in (400,403,404,409,413,429) else 502,
                        {'code':'runtime_rejected','action':action,'message':'Executor rejected this operation. Check status for the supported contract; no success or write is confirmed.'}) from None
                if isinstance(error,UNDELIVERED+DROPPED):
                    raise HTTPException(503,{'code':'executor_unavailable','action':action,'retry_after_s':30,
                        'message':'The executor was unavailable (restart or overload). '+('Nothing was executed.' if isinstance(error,UNDELIVERED) else 'The outcome is unknown: read the files before repeating a write.')},
                        headers={'Retry-After':'30'}) from None
                raise

    def remember(self,key,sha):
        self.known[key]=sha;self.known.move_to_end(key)
        while len(self.known)>KNOWN_HASHES:self.known.popitem(last=False)

    async def operate(self,scope,rid,payload,agent=None,workspace=None,thread=None,model=None):
        s=self.service;pid=scope['project'];action=payload['action'];base={'project':pid,'run':rid}
        if action=='status':
            return {'scope':scope['id'],'project_id':pid,'policy':scope['policy'],'expires':scope['expires'],'allowed_operations':sorted(OPERATIONS),
                'library_contract':{'discover':{'action':'library_status'},'list':{'action':'deps_list'}},
                **({'workspace':workspace,'workspaces':[w['name'] for w in self.workspaces(scope,agent)],'contract':CONTRACT} if agent else {})}
        if action in LIBRARY_ACTIONS:
            return await s.library.operate(pid,rid,payload)
        if action=='projects':
            if not agent:return {'workspaces':[],'project_id':pid}
            return {'workspaces':[{'name':w['name'],'project_id':w['project']} for w in self.workspaces(scope,agent)],'limit':MAX_WORKSPACES}
        if action in ('write','edit','run','godot_import','godot_run','godot_export'):
            usage=await s.worker({**base,'action':'usage'})
            if usage['bytes']>256*1024**2 or usage['files']>2000:raise HTTPException(413,'workspace limit; owner cleanup required')
        key=(scope['id'],agent,thread,pid,payload.get('path')) if agent and thread and payload.get('path') else None
        if action in ('write','edit'):
            # Optimistic concurrency. A missing expected_sha256 is filled only with the hash this
            # controller last returned to the same caller, thread, workspace and path; the current
            # hash is never revealed, so nobody can overwrite a version they have not seen.
            try:current=await s.worker({**base,'action':'read','path':payload['path']})
            except httpx.HTTPStatusError:current=None
            if action=='edit' and not current:
                raise edit_error(404,'edit_no_file',path=payload['path'],message='File does not exist; create it with write.')
            if current and current.get('sha256'):
                expected=payload.get('expected_sha256') or self.known.get(key)
                if not expected or expected!=current['sha256']:
                    if key:self.known.pop(key,None)
                    code='write_requires_hash' if not expected else 'write_conflict'
                    raise HTTPException(409,{'code':code,'message':'File changed or was never read by you: call read, then retry with expected_sha256 from that read. Nothing was written.',
                        'path':payload['path'],'next_action':{'action':'read','path':payload['path']}})
                payload={**payload,'expected_sha256':expected}
            replaced=None
            if action=='edit':
                if current.get('binary') or not isinstance(current.get('content'),str):raise edit_error(400,'edit_invalid',reason='binary file; use write')
                content,replaced=apply_edits(current['content'],edit_specs(payload['edits']))
                if len(content.encode())>1024**2:raise HTTPException(413,'write limit: 1 MiB')
                payload={'action':'write','path':payload['path'],'content':content,'expected_sha256':payload['expected_sha256']}
            try:
                result=await s.worker({**base,**payload,'create_only':not payload.get('expected_sha256')})
            except httpx.HTTPStatusError as error:
                # The executor checks the hash under its project lock: a change between the
                # read above and this write is a conflict, never retried or overwritten.
                if payload.get('expected_sha256') and error.response.status_code==400:
                    if key:self.known.pop(key,None)
                    raise HTTPException(409,{'code':'write_conflict','message':'File changed during the operation; nothing was written. Read it, then retry.',
                        'path':payload['path'],'next_action':{'action':'read','path':payload['path']}}) from None
                raise
            if key and result.get('sha256'):self.remember(key,result['sha256'])
            extra={}
            if replaced is not None:
                extra['replaced']=replaced
                skipped=[i for i,n in enumerate(replaced) if n==0]
                if skipped:extra['skipped']={'edits':skipped,'reason':'old equals new: nothing to change'}
            return {**result,**extra}
        if action in ('read','list'):
            try:result=await s.worker({**base,**payload})
            except httpx.HTTPStatusError:
                if action!='read':raise
                raise await read_failure(s.worker,base,payload['path']) from None
            if action=='read' and payload.get('expected_sha256') and result.get('sha256')!=payload['expected_sha256']:
                raise HTTPException(409,'file version differs from the requested hash')
            if action=='read' and key and result.get('sha256'):self.remember(key,result['sha256'])
            return result
        if action=='verify':
            await s.verify(rid,inline=True)
            result=s.get(rid)['result']
            out={k:v for k,v in result.items() if k in ('verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts')}
            principal=':'.join([scope['id'],agent or '',thread]) if thread else None
            out.update(await s.screenshots.receipt(s.get(rid),out.get('verification') or {},payload.get('attach',True),principal,model))
            notes=diagnose(out.get('verification'))
            if notes:out['diagnosis']=notes
            facts=out.get('verification') or {}
            if not facts.get('verified') and (facts.get('report') or {}).get('performance_limited') and out.get('preview_url'):
                out['verify_status']='performance_limited'
                out['verify_note']=('The page loads and renders without errors; only frame pacing is limited by the sandbox software WebGL, '
                    'so this gate cannot pass for this scene. Repeating verify on unchanged code returns the same cached result. '
                    'Do not optimise production graphics for the sandbox: rely on project tests and give the owner preview_url.')
            out.update(entrypoint='index.html',verification_scope='browser_runtime_only',task_completion_verified=False)
            return out
        commands={
            'godot_info':['nova-godot4','--version'],
            'godot_import':['nova-godot4','--headless','--path','.','--editor','--import'],
            'godot_run':['nova-godot4','--headless','--path','.','--fixed-fps','60','--quit-after','12'],
            'godot_export':['nova-godot4','--headless','--path','.','--export-release','Web','index.html'],
        }
        if action=='godot_run':
            argv=[*commands['godot_run'][:-1],str(payload.get('frames',12)),*([payload['scene']] if payload.get('scene') else [])]
            return await s.worker({**base,'action':'command','argv':argv,'timeout':120 if payload.get('scene') or payload.get('frames',12)>600 else 30,'budget_bytes':256*1024**2})
        if action=='godot_export':
            preset=await s.worker({**base,'action':'read','path':'export_presets.cfg'})
            import configparser
            cfg=configparser.ConfigParser(interpolation=None);cfg.read_string(preset.get('content',''))
            web=[section for section in cfg.sections() if re.fullmatch(r'preset\.\d+',section) and cfg.get(section,'name',fallback='')=='"Web"']
            if len(web)!=1 or cfg.get(web[0],'platform',fallback='')!='"Web"' or cfg.get(web[0]+'.options','variant/thread_support',fallback='true')!='false':
                raise HTTPException(400,'Web preset must explicitly use platform Web and variant/thread_support=false')
            return await s.worker({**base,'action':'command','argv':['python3','-c',EXPORT_SCRIPT],'timeout':120,'budget_bytes':256*1024**2})
        if action=='run':
            return await s.worker({**base,'action':'command','argv':payload['argv'],'timeout':payload['timeout'],'budget_bytes':256*1024**2,'library_bindings':s.library.bindings(pid)})
        result=await s.worker({**base,'action':'command','argv':commands[action],'timeout':120 if action in ('godot_import','godot_export') else 30,'budget_bytes':256*1024**2})
        return result


def run_argv(argv):
    if not isinstance(argv,list) or not 1<=len(argv)<=24 or any(not isinstance(a,str) or not a or len(a)>400 or any(ord(c)<32 for c in a) for a in argv):
        raise HTTPException(400,'argv must be a list of 1-24 non-empty strings')
    program=argv[0]
    if program not in RUN_PROGRAMS:raise HTTPException(403,'run allows only '+', '.join(sorted(RUN_PROGRAMS))+'; no shell, package installs or network')
    if program=='npm' and (len(argv)<2 or argv[1] not in NPM_COMMANDS):raise HTTPException(403,'npm is limited to: npm test, npm run <script>')
    for arg in argv[1:]:
        # Keep file arguments inside the workspace; the uid sandbox enforces the rest.
        if arg.startswith('/') or '..' in PurePosixPath(arg).parts or arg.startswith('~'):raise HTTPException(403,'arguments must stay inside the workspace')
    return argv


def godot_scene(value):
    if not isinstance(value,str) or not value.startswith('res://') or not value.endswith(('.tscn','.scn')):
        raise HTTPException(400,'scene must be a res:// path to a .tscn or .scn file')
    return 'res://'+project_path(value[len('res://'):])


def run_timeout(value):
    if type(value) is not int or not 1<=value<=120:raise HTTPException(400,'timeout must be 1-120 seconds')
    return value


def register(app,service,owner):
    scopes=ScopedRuntime(service);service.scopes=scopes
    @app.post('/convergence/internal/scoped-tool')
    async def scoped(body:dict,request:Request):
        return await scopes.tool(request.headers.get('X-Convergence-Scope',''),body)
    @app.post(PREFIX+'/runtime-scopes',dependencies=[Depends(owner)])
    async def create(body:dict):return await scopes.create(body)
    @app.post(PREFIX+'/runtime-scopes/{sid}/revoke',dependencies=[Depends(owner)])
    async def revoke(sid:str):return await scopes.revoke(sid)
    @app.post(PREFIX+'/runtime-scopes/{sid}/approve',dependencies=[Depends(owner)])
    async def approve(sid:str,body:dict):return await scopes.approve(sid,body)
    @app.post(PREFIX+'/runtime-scopes/{sid}/agents',dependencies=[Depends(owner)])
    async def grant_agent(sid:str,body:dict):return await scopes.grant_agent(sid,body)


def diagnose(verification):
    """Plain-language reading of the browser gate report, so an agent can act on it.

    Facts only from the report; changes no verdict."""
    report=(verification or {}).get('report') or {}
    notes=[]
    for view in report.get('viewports') or []:
        name=f"{view.get('name','viewport')} {view.get('width')}x{view.get('height')}"
        errors=view.get('page_errors') or []
        failed=view.get('failed_requests') or []
        if errors:notes.append(f"{name}: page errors: "+'; '.join(str(e)[:200] for e in errors[:3]))
        if failed:notes.append(f"{name}: requests that failed (no network; only workspace files are served): "+'; '.join(str(f)[:160] for f in failed[:3]))
        pixels=view.get('pixels') or {}
        if view.get('blank') or pixels.get('colors')==1:
            frames=(view.get('performance') or {}).get('frames')
            contexts=[c.get('type') for c in view.get('contexts') or [] if c.get('ok')]
            if not errors:
                ran='Scripts ran without errors'+(f" ({', '.join(contexts)} context created" if contexts else ' (')+(f", {frames} frames)" if frames else ')')
                notes.append(f"{name}: {ran}, but the screenshot is one solid color. What was drawn is invisible: the same color as the background "
                             "(for example white text on the default white page), outside the visible area, or cleared before the frame. "
                             "This is not a runtime restriction: give the page or canvas a background and draw with a contrasting color.")
            else:
                notes.append(f"{name}: the screenshot is one solid color; fix the page errors above first.")
        width=view.get('width') or 0
        for canvas in view.get('canvases') or []:
            if width and (canvas.get('width') or 0)>width*1.5 and view.get('mobile'):
                notes.append(f"{name}: the canvas is {canvas.get('width')}px wide on a {width}px screen: the page has no mobile viewport tag; "
                             'add <meta name="viewport" content="width=device-width, initial-scale=1">.')
                break
    return notes
