"""Approved n8n services delegated to an existing Lab lease. No AI or second executor.

Only the server selects the workspace. A short-lived bearer is delivered directly
to the approved webhook, claimed once by its pinned execution and never returned
to an agent. Runtime operations also require a live, pinned wrapper execution.
"""
import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import quote

from fastapi import HTTPException, Request
from .convergence import digest, TERMINAL
from .convergence_scopes import OPERATIONS, project_path


def inputs_for(selected, values):
    schema=selected['input_schema'];props=schema.get('properties',{})
    if not isinstance(values,dict) or set(values)-set(props):raise HTTPException(400,'unknown service inputs')
    for name in schema.get('required',[]):
        if name not in values:raise HTTPException(400,'required input: '+name)
    for name,value in values.items():
        spec=props[name];kind=spec.get('type')
        valid=(isinstance(value,str) if kind=='string' else type(value) is bool if kind=='boolean'
               else type(value) is int if kind=='integer' else type(value) in (int,float) if kind=='number' else False)
        if not valid or ('enum' in spec and value not in spec['enum']):raise HTTPException(400,'invalid input: '+name)
        if isinstance(value,str) and not spec.get('minLength',0)<=len(value)<=min(spec.get('maxLength',20000),20000):raise HTTPException(400,'input length: '+name)
        if type(value) in (int,float) and not spec.get('minimum',float('-inf'))<=value<=spec.get('maximum',float('inf')):raise HTTPException(400,'input bounds: '+name)
    return values


class Capabilities:
    def __init__(self,service):
        self.s=service;self.db=service.db;self.locks={};self.jobs={}
        self.db.x("CREATE TABLE IF NOT EXISTS cv_delegations(id TEXT PRIMARY KEY,run TEXT NOT NULL,project INTEGER NOT NULL,service TEXT NOT NULL,workflow TEXT NOT NULL,version TEXT NOT NULL,policy TEXT NOT NULL,secret_hash TEXT UNIQUE NOT NULL,root_execution TEXT,state TEXT NOT NULL,expires REAL NOT NULL,request_digest TEXT NOT NULL)")

    def auth(self,key):
        if not isinstance(key,str) or not hmac.compare_digest(key,self.s.private['tool_key']):raise HTTPException(401,'service authentication required')

    async def selected(self,sid):
        row=next((x for x in await self.s.services(refresh=True) if x['service_id']==sid),None)
        if not row:raise HTTPException(403,'service not approved or release changed')
        policy=row['input_schema'].get('x-nova-runtime')
        if not isinstance(policy,dict) or not policy.get('wrapper') or not policy.get('version'):raise HTTPException(403,'service has no approved runtime policy')
        if not set(policy.get('operations',[]))<=OPERATIONS:raise HTTPException(403,'unsupported service runtime policy')
        wrapper=await self.s.n8n('GET','workflows/'+quote(policy['wrapper'],safe=''))
        if wrapper.get('activeVersionId')!=policy['version']:raise HTTPException(409,'runtime wrapper release changed')
        return row,policy

    async def native(self,key,body):
        self.auth(key)
        eid=str(body.get('execution_id',''))
        if not re.fullmatch(r'\d{1,20}',eid):raise HTTPException(400,'execution id required')
        execution=await self.s.n8n('GET','executions/'+eid+'?includeData=true')
        approved=next((x for x in (self.s.private.get('capability_tool',{}),self.s.private.get('capability_discovery',{}))
            if x.get('id') and execution.get('workflowId')==x['id'] and execution.get('workflowVersionId')==x.get('version')),None)
        if not approved or execution.get('status')!='running':raise HTTPException(403,'unapproved capability caller')
        payload=body.get('payload')
        if isinstance(payload,str):
            try:payload=json.loads(payload)
            except ValueError:raise HTTPException(400,'payload must be JSON')
        if not isinstance(payload,dict) or set(payload)-{'action','service_id','inputs','lab_context'}:raise HTTPException(400,'invalid capability request')
        if approved.get('read_only') and payload.get('action')!='list':raise HTTPException(403,'discovery identity cannot invoke services')
        context=payload.get('lab_context')
        if not isinstance(context,str):raise HTTPException(403,'active Lab context required')
        row=self.db.one('SELECT * FROM cv_runs WHERE id=?',(context.split('.')[0],))
        if not row:raise HTTPException(403,'unknown Lab parent')
        parent=await self.s.scopes.lab_parent({'project':row['project']},execution.get('data',{}).get('parentAgentRun') or {},context)
        if not parent:raise HTTPException(403,'active native Lab parent required')
        if payload.get('action')=='list':
            rows=await self.s.services(refresh=True)
            return {'services':[{'service_id':r['service_id'],'title':r['title'],'description':r['description'],
                'input_schema':{k:v for k,v in r['input_schema'].items() if k!='x-nova-runtime'}} for r in rows if r['input_schema'].get('x-nova-runtime')]}
        if payload.get('action','invoke')!='invoke':raise HTTPException(400,'unsupported capability action')
        native_parent=execution.get('data',{}).get('parentAgentRun') or {}
        pending=next((x for x in parent['result'].get('approvals',[]) if x.get('id')==native_parent.get('toolCallId') and x.get('name')=='nova_service'),None)
        if not pending or not pending.get('service_release'):raise HTTPException(403,'version-bound native service approval required')
        return await self.start(parent['id'],payload.get('service_id'),payload.get('inputs',{}),'native:'+eid,pending['service_release'])

    async def preflight(self,project,sid,values):
        if type(project) is not int or not self.db.one('SELECT id FROM cv_projects WHERE id=?',(project,)):raise HTTPException(400,'unknown project')
        selected,_=await self.selected(sid);inputs_for(selected,values)
        return {'service_id':sid,'project_id':project,'workflow_id':selected['workflow_id'],
            'approved_version':selected['live_version'],'eligible':True,'invoked':False,'requires_native_approval':True,'requires_active_parent_on_invocation':True}

    async def approval_release(self,approval):
        """Check availability before showing/resuming a paid native approval.

        This never approves/denies/resumes a native call or invokes a service.
        Non-capability approvals retain their existing policy unchanged.
        """
        if approval.get('name')!='nova_service':return None
        try:
            args=approval.get('arguments',{})
            if isinstance(args,str):args=json.loads(args)
            payload=args.get('payload') if isinstance(args,dict) else None
            if isinstance(payload,str):payload=json.loads(payload)
        except (ValueError,TypeError):raise HTTPException(400,'invalid service approval arguments')
        if not isinstance(payload,dict):raise HTTPException(400,'invalid service approval arguments')
        if payload.get('action')=='list':raise HTTPException(409,'use read-only nova_services discovery; no execution approval is needed')
        if payload.get('action','invoke')!='invoke':raise HTTPException(400,'unsupported service approval action')
        selected,_=await self.selected(payload.get('service_id'));values=inputs_for(selected,payload.get('inputs',{}))
        return {'service_id':selected['service_id'],'version':selected['live_version'],'inputs_digest':digest(values)}

    async def start(self,rid,sid,values,key,approved_release=None):
        row=self.s.get(rid)
        if row['state']!='running':raise HTTPException(403,'Lab parent is not active')
        selected,policy=await self.selected(sid);values=inputs_for(selected,values)
        if approved_release is not None and approved_release!={'service_id':sid,'version':selected['live_version'],'inputs_digest':digest(values)}:
            raise HTTPException(409,'native approval release or inputs changed')
        if row['agent_id']=='workflow:'+selected['workflow_id'] and row['version']!=selected['live_version']:
            raise HTTPException(409,'service release changed after admission')
        did=hashlib.sha256((rid+':'+key).encode()).hexdigest()[:32]
        checksum=digest({'service':sid,'inputs':values,'project':row['project']})
        old=self.db.one('SELECT * FROM cv_delegations WHERE id=?',(did,))
        if old:
            if old['request_digest']!=checksum:raise HTTPException(409,'capability idempotency conflict')
            return self.receipt(old)
        if self.db.one("SELECT id FROM cv_delegations WHERE run=? AND state IN ('issued','running')",(rid,)):raise HTTPException(409,'parent already has an active capability')
        workflow=await self.s.n8n('GET','workflows/'+selected['workflow_id'])
        graph=workflow.get('activeVersion') or workflow
        triggers=[n for n in graph['nodes'] if n['type']=='n8n-nodes-base.webhook' and not n.get('disabled')]
        if len(triggers)!=1 or triggers[0]['parameters'].get('authentication')!='headerAuth' or workflow.get('activeVersionId')!=selected['live_version']:raise HTTPException(409,'authenticated published webhook required')
        endpoint=triggers[0]['parameters']['path']
        if not re.fullmatch(r'[A-Za-z0-9_./-]+',endpoint) or '..' in endpoint:raise HTTPException(403,'invalid service endpoint')
        token=secrets.token_urlsafe(48)
        self.db.x('INSERT INTO cv_delegations VALUES(?,?,?,?,?,?,?,?,NULL,?,?,?)',(did,rid,row['project'],sid,selected['workflow_id'],selected['live_version'],json.dumps(policy),hashlib.sha256(token.encode()).hexdigest(),'issued',time.time()+1800,checksum))
        self.s.event(rid,'capability_started',{'id':did,'service':sid,'version':selected['live_version'],'project':row['project']})
        async def execute():
            try:
                response=await self.s.client.post(self.s.private['n8n_url']+'/webhook/'+endpoint,
                    json={**values,'nova_delegation':token},headers={'X-Convergence-Key':self.s.private['tool_key']},timeout=1800)
                response.raise_for_status();value=response.json()
                if self.s.get(rid)['state']!='running':return
                claimed=self.delegation(token)
                if claimed['state']!='running' or not claimed['root_execution']:raise ValueError('service did not claim its runtime delegation')
                latest=self.s.get(rid)['result']
                # Model claims cannot replace independent execution verification.
                passed=bool(latest.get('verification',{}).get('verified'))
                completion=policy.get('completion')
                if completion and value.get(completion['field'])!=completion['value']:passed=False
                state='succeeded' if passed else 'unverified'
                self.db.x("UPDATE cv_delegations SET state='done' WHERE id=? AND state='running'",(did,))
                self.db.x('UPDATE cv_runs SET state=?,result=?,updated=? WHERE id=? AND state=\'running\'',(state,json.dumps({**latest,'service':sid,'service_result':value,'text':json.dumps(value,ensure_ascii=False),'approvals':[]}),time.time(),rid))
                self.s.event(rid,'capability_completed',{'id':did,'service':sid,'state':state})
            except asyncio.CancelledError:raise
            except Exception as error:
                self.db.x("UPDATE cv_delegations SET state='failed' WHERE id=? AND state IN ('issued','running')",(did,))
                self.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=? AND state='running'",(time.time(),rid))
                self.s.event(rid,'capability_failed',{'id':did,'error':type(error).__name__})
            finally:self.jobs.pop(did,None)
        self.jobs[did]=asyncio.create_task(execute())
        return self.receipt(self.db.one('SELECT * FROM cv_delegations WHERE id=?',(did,)))

    def receipt(self,row):return {'capability_id':row['id'],'parent_task_id':row['run'],'project_id':row['project'],'status':row['state'],'asynchronous':True}

    def delegation(self,token):
        if not isinstance(token,str) or not 32<=len(token)<=128:raise HTTPException(403,'delegation required')
        row=self.db.one('SELECT * FROM cv_delegations WHERE secret_hash=?',(hashlib.sha256(token.encode()).hexdigest(),))
        if not row or row['expires']<=time.time() or row['state'] not in ('issued','running'):raise HTTPException(403,'delegation inactive')
        parent=self.s.get(row['run'])
        if parent['state']!='running' or parent['project']!=row['project']:raise HTTPException(403,'delegation parent inactive')
        return row

    async def execution(self,eid,wid,version):
        if not isinstance(eid,str) or not re.fullmatch(r'\d{1,20}',eid):raise HTTPException(403,'live execution required')
        row=await self.s.n8n('GET','executions/'+eid+'?includeData=true')
        if row.get('workflowId')!=wid or row.get('workflowVersionId')!=version or row.get('status')!='running':raise HTTPException(403,'execution identity or pinned release refused')
        return row

    async def claim(self,key,body):
        self.auth(key);row=self.delegation(body.get('delegation'));eid=body.get('execution_id')
        await self.execution(eid,row['workflow'],row['version'])
        # One root execution only; replay cannot move a delegation to another task.
        self.db.x("UPDATE cv_delegations SET root_execution=?,state='running' WHERE id=? AND root_execution IS NULL AND state='issued'",(eid,row['id']))
        current=self.delegation(body.get('delegation'))
        if current['root_execution']!=eid:raise HTTPException(403,'delegation already claimed by another execution')
        return {'project_id':row['project'],'parent_task_id':row['run'],'capability_id':row['id']}

    async def runtime(self,key,body):
        self.auth(key);row=self.delegation(body.get('delegation'));policy=json.loads(row['policy'])
        if not row['root_execution']:raise HTTPException(403,'delegation not claimed')
        await self.execution(row['root_execution'],row['workflow'],row['version'])
        eid=body.get('execution_id');await self.execution(eid,policy['wrapper'],policy['version'])
        payload=body.get('payload')
        if isinstance(payload,str):
            try:payload=json.loads(payload)
            except ValueError:raise HTTPException(400,'invalid operation JSON')
        if not isinstance(payload,dict):raise HTTPException(400,'operation required')
        action=payload.get('action')
        if action not in policy['operations']:raise HTTPException(403,'operation outside approved capability')
        allowed={'action'}|({'path','expected_sha256'} if action=='read' else {'path','content','expected_sha256'} if action=='write' else set())
        if set(payload)-allowed:raise HTTPException(400,'operation cannot override project or parent')
        if action in ('read','write'):
            payload={**payload,'path':project_path(payload.get('path'))}
            expected=payload.get('expected_sha256')
            if expected is not None and (not isinstance(expected,str) or not re.fullmatch(r'[a-f0-9]{64}',expected)):raise HTTPException(400,'invalid file hash')
        if action=='write' and (not isinstance(payload.get('content'),str) or len(payload['content'].encode())>1024**2):raise HTTPException(413,'write limit: 1 MiB')
        lock=self.locks.setdefault(row['run'],asyncio.Lock())
        async with lock:
            self.delegation(body.get('delegation'))
            key='capability:'+row['id']+':'+eid;checksum=digest(payload)
            old=self.db.one('SELECT * FROM cv_tool_receipts WHERE key=?',(key,))
            if old:
                if old['digest']!=checksum:raise HTTPException(409,'operation idempotency conflict')
                if old['state']=='done':return json.loads(old['result'])
                raise HTTPException(409,'operation outcome uncertain')
            count=self.db.one('SELECT COUNT(*) AS n FROM cv_tool_receipts WHERE run=? AND key LIKE ?',(row['run'],'capability:%'))['n']
            if count>=120:raise HTTPException(429,'capability operation limit')
            self.db.x("INSERT INTO cv_tool_receipts VALUES(?,?,?,'executing',NULL)",(key,row['run'],checksum))
            if action in ('write','godot_import','godot_run','godot_export'):
                result=self.s.get(row['run'])['result']
                for field in ('verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts'):result.pop(field,None)
                self.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps(result),row['run']))
            scope={'id':'capability:'+row['id'],'project':row['project'],'policy':1,'expires':row['expires']}
            result=await self.s.scopes.operate(scope,row['run'],payload)
            self.delegation(body.get('delegation'))
            ok=result.get('exit_code',0)==0 and not result.get('timed_out') and not result.get('quota_exceeded')
            if action.startswith('godot_') and 'ERROR:' in result.get('output',''):ok=False
            if action=='verify':ok=bool(result.get('verification',{}).get('verified'))
            result={**result,'ok':ok,'project_id':row['project'],'operation_id':row['run'],'scope':scope['id']}
            self.db.x("UPDATE cv_tool_receipts SET state='done',result=? WHERE key=?",(json.dumps(result),key))
            self.s.event(row['run'],'runtime',{'action':action,'path':payload.get('path'),'capability_id':row['id'],'execution_id':eid})
            return result

    async def cancel(self,rid):
        for row in self.db.all("SELECT * FROM cv_delegations WHERE run=? AND state IN ('issued','running')",(rid,)):
            self.db.x("UPDATE cv_delegations SET state='cancelled',expires=0 WHERE id=?",(row['id'],))
            if row['id'] in self.jobs:self.jobs[row['id']].cancel()
            if row['root_execution']:
                try:await self.s.n8n('POST','executions/'+row['root_execution']+'/stop',{})
                except Exception:pass  # Runtime is revoked regardless of n8n stop availability.


def register(app,service):
    service.capabilities=Capabilities(service)
    for suffix,method in [('invoke',service.capabilities.native),('claim',service.capabilities.claim),('runtime',service.capabilities.runtime)]:
        def endpoint(fn):
            async def handle(body:dict,request:Request):return await fn(request.headers.get('X-Convergence-Key',''),body)
            return handle
        app.post('/convergence/internal/capabilities/'+suffix)(endpoint(method))
