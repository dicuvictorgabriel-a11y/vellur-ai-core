"""Revocable n8n workflow principals over the existing project executor, not an AI engine.

A principal's key is kept in an n8n credential. Each call also proves an executing,
owner-approved workflow/version through n8n's API. Missing native-agent metadata is
never filled in or trusted from a model. Legacy native authorization remains separate.
"""
import asyncio
import hashlib
import hmac
import json
from pathlib import PurePosixPath
import re
import time
import httpx

from fastapi import Depends, HTTPException, Request
from .convergence import digest, PREFIX, TERMINAL

POLICY=1
OPERATIONS={'read','list','write','godot_info','godot_import','godot_run','godot_export','verify','status'}


def project_path(value):
    if not isinstance(value,str) or not value or len(value)>240 or '\\' in value or ':' in value or any(ord(c)<32 for c in value):
        raise HTTPException(400,'invalid project path')
    path=PurePosixPath(value)
    if not path.parts or path.is_absolute() or any(p in ('.','..') or p.startswith('.') for p in path.parts):
        raise HTTPException(403,'path is outside the approved source area')
    return str(path)


class ScopedRuntime:
    def __init__(self,service):
        self.service=service;self.db=service.db;self.locks={}
        self.db.x('CREATE TABLE IF NOT EXISTS cv_runtime_scopes(id TEXT PRIMARY KEY,project INTEGER NOT NULL,secret_hash TEXT UNIQUE NOT NULL,workflow TEXT NOT NULL,workflow_version TEXT NOT NULL,agents TEXT NOT NULL,enabled INTEGER NOT NULL,expires REAL NOT NULL,policy INTEGER NOT NULL)')
        self.db.x('CREATE TABLE IF NOT EXISTS cv_scope_calls(scope TEXT NOT NULL,execution TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(scope,execution))')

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
        self.service.event('scope:'+sid,'scope_granted',{'scope':sid,'project':pid,'workflow':workflow['id'],'policy':POLICY})
        return {'id':sid,'project':pid,'policy':POLICY,'expires_in_days':30}

    async def revoke(self,sid):
        scope=self.db.one('SELECT * FROM cv_runtime_scopes WHERE id=?',(sid,))
        if not scope:raise HTTPException(404,'unknown runtime scope')
        self.db.x('UPDATE cv_runtime_scopes SET enabled=0 WHERE id=?',(sid,))
        self.db.x('UPDATE cv_grants SET expires=0 WHERE project=?',(scope['project'],))
        for r in self.db.all("SELECT id FROM cv_runs WHERE project=? AND (agent_id=? OR id IN (SELECT run FROM cv_tool_receipts WHERE key LIKE ?)) AND state NOT IN ('succeeded','unverified','failed','cancelled','interrupted')",(scope['project'],'scope:'+sid,'scope:'+sid+':%')):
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
        if isinstance(payload,str):
            try:payload=json.loads(payload)
            except ValueError:raise HTTPException(400,'payload must be JSON')
        if not isinstance(payload,dict) or not isinstance(payload.get('action'),str):raise HTTPException(400,'payload must contain the operation directly, for example {"action":"status"}; do not wrap payload inside payload')
        if payload['action'] not in OPERATIONS:raise HTTPException(403,'operation is not preauthorized; use the existing owner-approved path')
        payload=dict(payload);context=payload.pop('lab_context',None)
        action=payload['action']
        allowed={'action'}|({'path','expected_sha256'} if action=='read' else {'path','content','expected_sha256'} if action=='write' else set())
        if set(payload)-allowed:raise HTTPException(400,'unsupported operation fields')
        if action in ('read','write'):payload={**payload,'path':project_path(payload.get('path'))}
        if action=='write':
            if not isinstance(payload.get('content'),str) or len(payload['content'].encode())>1024**2:raise HTTPException(413,'write limit: 1 MiB')
        if action in ('read','write'):
            expected=payload.get('expected_sha256')
            if expected is not None and (not isinstance(expected,str) or not re.fullmatch(r'[0-9a-f]{64}',expected)):raise HTTPException(400,'invalid expected hash')
        lock=self.locks.setdefault(scope['id'],asyncio.Lock())
        if lock.locked():raise HTTPException(429,'scope has an operation in progress')
        async with lock:
            parent_run=await self.lab_parent(scope,parent,context)
            recent=self.db.one('SELECT COUNT(*) AS n FROM cv_scope_calls WHERE scope=? AND created>?',(scope['id'],time.time()-3600))['n']
            old=self.db.one('SELECT execution FROM cv_scope_calls WHERE scope=? AND execution=?',(scope['id'],eid))
            if not old and recent>=120:raise HTTPException(429,'scope limit: 120 operations per hour')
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
            self.db.x('INSERT OR IGNORE INTO cv_scope_calls VALUES(?,?,?)',(scope['id'],eid,time.time()))
            self.service.event(rid,'scoped_identity',{'scope':scope['id'],'execution_id':eid,'workflow':scope['workflow'],'native_agent':parent.get('agentId'),'policy':POLICY})
            try:
                if action in ('write','godot_import','godot_run','godot_export'):
                    result=self.service.get(rid)['result']
                    for field in ('verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts'):result.pop(field,None)
                    self.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps(result),rid))
                receipt=await self.operate(scope,rid,payload)
                latest=self.db.one('SELECT enabled,expires FROM cv_runtime_scopes WHERE id=?',(scope['id'],))
                if not latest['enabled'] or latest['expires']<=time.time() or self.service.get(rid)['state'] in ('cancelled','interrupted'):raise HTTPException(403,'scope revoked or operation cancelled')
                if parent_run and self.service.get(rid)['state']!='running':raise HTTPException(403,'Lab lease is no longer active')
                ok=receipt.get('exit_code',0)==0 and not receipt.get('timed_out') and not receipt.get('quota_exceeded')
                if action.startswith('godot_') and 'ERROR:' in receipt.get('output',''):ok=False
                if action=='verify':ok=bool(receipt.get('verification',{}).get('verified'))
                receipt={**receipt,'ok':ok,'scope':scope['id'],'project_id':scope['project'],'operation_id':rid}
                self.db.x("UPDATE cv_tool_receipts SET state='done',result=? WHERE key=?",(json.dumps(receipt),receipt_key))
                if not parent_run:
                    result={**self.service.get(rid)['result'],'runtime_receipt':receipt,'text':'VISION · '+action+(' passed' if ok else ' needs attention'),'approvals':[]}
                    self.db.x('UPDATE cv_runs SET state=?,result=?,updated=? WHERE id=?',('succeeded' if ok else 'failed',json.dumps(result),time.time(),rid))
                self.service.event(rid,'runtime',{'action':action,'path':payload.get('path'),'scope':scope['id']})
                return receipt
            except BaseException as error:
                if not parent_run:self.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=? AND state='running'",(time.time(),rid))
                self.service.event(rid,'failed',{'error':type(error).__name__})
                if isinstance(error,httpx.HTTPStatusError):raise HTTPException(409,'Runtime refused the operation; reread existing files and inspect the project before retrying') from None
                raise

    async def operate(self,scope,rid,payload):
        s=self.service;pid=scope['project'];action=payload['action'];base={'project':pid,'run':rid}
        if action=='status':return {'scope':scope['id'],'project_id':pid,'policy':scope['policy'],'expires':scope['expires'],'allowed_operations':sorted(OPERATIONS)}
        if action in ('write','godot_import','godot_run','godot_export'):
            usage=await s.worker({**base,'action':'usage'})
            if usage['bytes']>256*1024**2 or usage['files']>2000:raise HTTPException(413,'workspace limit; owner cleanup required')
        if action in ('read','list','write'):
            result=await s.worker({**base,**payload,**({'create_only':not payload.get('expected_sha256')} if action=='write' else {})})
            if action=='read' and payload.get('expected_sha256') and result.get('sha256')!=payload['expected_sha256']:
                raise HTTPException(409,'file version differs from the requested hash')
            return result
        if action=='verify':
            await s.verify(rid,inline=True)
            result=s.get(rid)['result']
            return {k:v for k,v in result.items() if k in ('verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts')}
        commands={
            'godot_info':['nova-godot4','--version'],
            'godot_import':['nova-godot4','--headless','--path','.','--editor','--import'],
            'godot_run':['nova-godot4','--headless','--path','.','--fixed-fps','60','--quit-after','12'],
            'godot_export':['nova-godot4','--headless','--path','.','--export-release','Web','index.html'],
        }
        if action=='godot_export':
            preset=await s.worker({**base,'action':'read','path':'export_presets.cfg'})
            import configparser
            cfg=configparser.ConfigParser(interpolation=None);cfg.read_string(preset.get('content',''))
            web=[section for section in cfg.sections() if re.fullmatch(r'preset\.\d+',section) and cfg.get(section,'name',fallback='')=='"Web"']
            if len(web)!=1 or cfg.get(web[0],'platform',fallback='')!='"Web"' or cfg.get(web[0]+'.options','variant/thread_support',fallback='true')!='false':
                raise HTTPException(400,'Web preset must explicitly use platform Web and variant/thread_support=false')
        result=await s.worker({**base,'action':'command','argv':commands[action],'timeout':120 if action in ('godot_import','godot_export') else 30,'budget_bytes':256*1024**2})
        return result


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
