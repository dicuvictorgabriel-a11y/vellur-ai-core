"""Experimental NOVA facade. n8n owns the agent loop and pending approvals.

This module stores workspace facts, admission receipts and UI projections only.
It never calls a model directly or decides to continue/correct an agent run.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import mimetypes
from .library_store import resolve as library_asset
from pathlib import Path
import secrets
import time
from urllib.parse import quote, urlsplit, unquote
import uuid

from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
import httpx

from .auth import Auth, COOKIE

PREFIX = "/autopilot/api/convergence"
TERMINAL = {"succeeded", "unverified", "failed", "cancelled", "interrupted"}


def previewable(facts):
    """A page the gate could not pass only because sandbox frame pacing limits coverage: it loaded, ran without
    errors or failed requests and drew something. It stays unverified, but the owner can still open it."""
    report=(facts or {}).get('report') or {}
    views=report.get('viewports') or []
    return bool(facts.get('source_unchanged') and report.get('execution_ok') and report.get('performance_limited')
        and (report.get('validation') or {}).get('status')!='failed' and 'index.html' in (facts.get('manifest') or {}) and views
        and not any(v.get('page_errors') or v.get('failed_requests') or v.get('load_error') or v.get('blank') or (v.get('status') or 200)>=400 for v in views))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Convergence:
    def __init__(self, db, private, transport=None):
        self.db, self.private = db, private
        self.client = httpx.AsyncClient(timeout=180, transport=transport)
        self.worker_client=(httpx.AsyncClient(timeout=180,transport=httpx.AsyncHTTPTransport(uds=private['worker_socket']))
            if private.get('worker_socket') else self.client)
        from .convergence_library import Library
        self.library = Library(self)
        from .screenshot_delivery import ScreenshotDelivery
        self.screenshots=ScreenshotDelivery(self)
        self.jobs = {}
        self.catalog_cache = (0, [])
        self.db.x("CREATE TABLE IF NOT EXISTS cv_projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,created REAL NOT NULL)")
        self.db.x("CREATE TABLE IF NOT EXISTS cv_runs(id TEXT PRIMARY KEY,project INTEGER NOT NULL,request TEXT NOT NULL,request_key TEXT UNIQUE NOT NULL,digest TEXT NOT NULL,agent_id TEXT NOT NULL,version TEXT NOT NULL,state TEXT NOT NULL,thread TEXT,conversation TEXT,result TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL,updated REAL NOT NULL)")
        self.db.x("CREATE TABLE IF NOT EXISTS cv_events(id INTEGER PRIMARY KEY,run TEXT NOT NULL,kind TEXT NOT NULL,data TEXT NOT NULL,created REAL NOT NULL)")
        self.db.x("CREATE TABLE IF NOT EXISTS cv_tool_receipts(key TEXT PRIMARY KEY,run TEXT NOT NULL,digest TEXT NOT NULL,state TEXT NOT NULL,result TEXT)")
        self.db.x("CREATE TABLE IF NOT EXISTS cv_attachments(id TEXT PRIMARY KEY,project INTEGER NOT NULL,name TEXT NOT NULL,path TEXT NOT NULL,bytes INTEGER NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL)")
        self.db.x('CREATE TABLE IF NOT EXISTS cv_grants(hash TEXT PRIMARY KEY,project INTEGER NOT NULL,run TEXT NOT NULL,kind TEXT NOT NULL,data TEXT NOT NULL,expires REAL NOT NULL)')
        self.db.x('CREATE TABLE IF NOT EXISTS cv_verifications(project INTEGER NOT NULL,fingerprint TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(project,fingerprint))')
        if 'input_data' not in [r['name'] for r in self.db.all('PRAGMA table_info(cv_runs)')]:
            self.db.x("ALTER TABLE cv_runs ADD COLUMN input_data TEXT NOT NULL DEFAULT '{}'")

    async def n8n(self, method, path, body=None):
        r = await self.client.request(method, self.private["n8n_url"] + "/api/v1/" + path,
                                      json=body, headers={"X-N8N-API-KEY": self.private["api_key"]})
        r.raise_for_status()
        return r.json()

    async def agent(self):
        return await self.n8n("GET", "agents/" + self.private["agent_id"])

    async def services(self, refresh=False):
        if not self.private.get('service_table'):
            return []
        stamp, cached = self.catalog_cache
        if not refresh and time.monotonic() - stamp < 30:
            return cached
        data = await self.n8n('GET', 'data-tables/' + self.private['service_table'] + '/rows?limit=100')
        rows = data.get('data', data.get('rows', []))
        services = []
        for row in rows:
            if row.get('approved') is not True or row.get('enabled') is not True:
                continue
            try:
                workflow = await self.n8n('GET', 'workflows/' + quote(row['workflow_id'], safe=''))
                if not workflow.get('activeVersionId') or workflow['activeVersionId'] != row['live_version']:
                    continue
                schema = json.loads(row['input_schema'])
                if schema.get('type') != 'object':
                    continue
                services.append({**row, 'input_schema': schema})
            except (KeyError, ValueError, httpx.HTTPError):
                continue
        self.catalog_cache = (time.monotonic(), services)
        return services

    def event(self, rid, kind, value):
        self.db.x("INSERT INTO cv_events(run,kind,data,created) VALUES(?,?,?,?)", (rid, kind, json.dumps(value), time.time()))

    def get(self, rid):
        row = self.db.one("SELECT * FROM cv_runs WHERE id=?", (rid,))
        if not row:
            raise HTTPException(404, "unknown execution")
        row["result"] = json.loads(row["result"])
        row['input_data']=json.loads(row['input_data'])
        return row

    def admit(self, body, key, agent):
        if not isinstance(key, str) or not 8 <= len(key) <= 128:
            raise HTTPException(400, "Idempotency-Key required")
        project, message = body.get("project"), body.get("message")
        if type(project) is not int or not self.db.one("SELECT id FROM cv_projects WHERE id=?", (project,)):
            raise HTTPException(400, "unknown project")
        if not isinstance(message, str) or not 1 <= len(message) <= 20000:
            raise HTTPException(400, "invalid message")
        checksum = digest(body)
        prior = None
        if body.get('revision_of'):
            prior = self.get(body['revision_of'])
            if prior['project'] != project or prior['state'] not in TERMINAL:
                raise HTTPException(409, 'revision must reference a finished run in this project')
        with self.db.transaction() as con:
            old = con.execute("SELECT id,digest FROM cv_runs WHERE request_key=?", (key,)).fetchone()
            if old:
                if old["digest"] != checksum:
                    raise HTTPException(409, "idempotency key payload conflict")
                return old["id"], False
            if con.execute("SELECT id FROM cv_runs WHERE state IN ('running','waiting_approval','verifying') LIMIT 1").fetchone():
                raise HTTPException(409, "experimental capacity: one active request")
            if not agent.get("activeVersionId"):
                raise HTTPException(503, "agent has no published version")
            rid = uuid.uuid4().hex
            now = time.time()
            con.execute("INSERT INTO cv_runs(id,project,request,request_key,digest,agent_id,version,state,created,updated) VALUES(?,?,?,?,?,?,?,'running',?,?)",
                        (rid, project, message, key, checksum, agent["id"], agent["activeVersionId"], now, now))
            con.execute('UPDATE cv_runs SET input_data=? WHERE id=?',(json.dumps(body),rid))
            if prior and prior['agent_id'] == agent['id'] and not prior['result'].get('native_session_blocked'):
                con.execute('UPDATE cv_runs SET conversation=?,thread=? WHERE id=?', (prior['conversation'], prior['thread'], rid))
        self.event(rid, "admitted", {"agent": agent["id"], "version": agent["activeVersionId"]})
        return rid, True

    def spawn(self, rid, body, approval=None):
        async def run():
            try:
                await self.turn(rid, body, approval)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                # Never store HTTP headers, credential values or remote error bodies.
                if self.get(rid)["state"] not in TERMINAL:
                    self.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=?", (time.time(), rid))
                    self.event(rid, "failed", {"error": type(e).__name__})
            finally:
                self.jobs.pop(rid, None)
        self.jobs[rid] = asyncio.create_task(run())

    async def turn(self, rid, body, approval=None):
        row = self.get(rid)
        current = await self.agent()
        if current["activeVersionId"] != row["version"]:
            raise RuntimeError("published agent changed; refusing mixed release")
        base = "/agent-webhook/" + row["agent_id"]
        if approval is None:
            path = base + "/responses"
            attachments=self.db.all('SELECT id,name,path,sha256 FROM cv_attachments WHERE project=? ORDER BY created LIMIT 50',(row['project'],))
            envelope={'request_id':rid,'project_id':row['project'],'request':body['message'],'attachments':attachments}
            context=self.scopes.context_for(row) if hasattr(self,'scopes') else None
            if context:envelope['runtime_context']=context
            request = {"input": json.dumps(envelope,ensure_ascii=False)}
            if row["conversation"]:
                request["conversation"] = row["conversation"]
        else:
            pending = row["result"].get("approvals", [])
            selected = next((p for p in pending if p["id"] == approval["id"]), None)
            if not selected:
                raise HTTPException(409, "approval is no longer pending")
            if hasattr(self,'capabilities'):
                try:
                    release=await self.capabilities.approval_release(selected)
                    if release is not None and release!=selected.get('service_release'):
                        raise HTTPException(409,'approved service release changed; a new request and approval are required')
                except HTTPException as error:
                    self.block_approvals(rid,[{'id':selected['id'],'tool':selected.get('name'),'reason':str(error.detail),'code':error.status_code}])
                    return
                except httpx.HTTPError:
                    self.block_approvals(rid,[{'id':selected['id'],'tool':selected.get('name'),'reason':'service availability could not be verified','code':503}])
                    return
            path = urlsplit(selected["url"]).path
            if not path.startswith(base + "/approvals/" + quote(row["conversation"], safe="") + "/"):
                raise RuntimeError("invalid approval URL")
            request = {"approved": approval["approved"], "scope": "once"}
        r = await self.client.post(self.private["n8n_url"] + path, json=request,
                                   headers={"X-Convergence-Channel": self.private["channel_key"]})
        r.raise_for_status()
        data = r.json()
        approvals = [v for v in data.get("output", []) if v.get("type") == "approval_request"]
        text = "\n".join(c.get("text", "") for o in data.get("output", []) for c in o.get("content", []))
        conversation = data["conversation"]["id"]
        thread = row["agent_id"] + ":webhook:" + conversation
        blocked=[]
        if hasattr(self,'capabilities'):
            for item in approvals:
                try:
                    release=await self.capabilities.approval_release(item)
                    if release is not None:item['service_release']=release
                except HTTPException as error:
                    blocked.append({'id':item['id'],'tool':item.get('name'),'reason':str(error.detail),'code':error.status_code})
                except httpx.HTTPError:
                    blocked.append({'id':item['id'],'tool':item.get('name'),'reason':'service availability could not be verified','code':503})
        if blocked:
            self.db.x('UPDATE cv_runs SET conversation=?,thread=? WHERE id=? AND state NOT IN (\'cancelled\',\'interrupted\')',(conversation,thread,rid))
            self.block_approvals(rid,blocked)
            return
        # A late response cannot reopen a cancelled request.
        latest=self.get(rid)['result']
        result = {**latest,"text": text, "approvals": approvals, "response_id": data.get("id")}
        # Native completion is not independent verification of a deliverable.
        state = "waiting_approval" if approvals else ('succeeded' if latest.get('verification',{}).get('verified') else "unverified")
        if hasattr(self,'capabilities') and self.db.one("SELECT id FROM cv_delegations WHERE run=? AND state IN ('issued','running')",(rid,)):
            state='running'
        elif hasattr(self,'capabilities') and self.db.one('SELECT id FROM cv_delegations WHERE run=?',(rid,)):
            state=self.get(rid)['state']
        self.db.x("UPDATE cv_runs SET state=?,conversation=?,thread=?,result=?,updated=? WHERE id=? AND state NOT IN ('cancelled','interrupted')",
                  (state, conversation, thread, json.dumps(result), time.time(), rid))
        self.event(rid, "approval_requested" if approvals else "agent_finished", {"text": text, "approval_count": len(approvals)})

    def block_approvals(self,rid,blocked):
        # Fail closed without resuming the model or leaving an actionable UI loop.
        # The abandoned native HITL checkpoint has no active runtime lease. A
        # revision starts a fresh native session, retaining the project/task history.
        result={**self.get(rid)['result'],'approvals':[],'blocked_approvals':blocked,'native_session_blocked':True,
            'text':'Service approval blocked before execution: '+'; '.join(x['reason'] for x in blocked)}
        self.db.x("UPDATE cv_runs SET state='unverified',result=?,updated=? WHERE id=? AND state NOT IN ('cancelled','interrupted')",(json.dumps(result),time.time(),rid))
        self.event(rid,'approval_blocked',{'blocked':blocked,'model_resumed':False,'service_invoked':False})

    async def tool(self, body):
        execution = str(body.get("execution_id", ""))
        if not execution or len(execution) > 100:
            raise HTTPException(400, "missing native workflow execution")
        data = await self.n8n("GET", "executions/" + quote(execution, safe="") + "?includeData=true")
        if data.get("workflowId") not in self.private["tool_workflows"]:
            raise HTTPException(403, "unapproved workflow caller")
        parent = data.get("data", {}).get("parentAgentRun") or {}
        if any(not isinstance(parent.get(k),str) or not parent[k] for k in ('agentId','threadId','runId','toolCallId')):
            raise HTTPException(403,'native execution identity incomplete')
        if parent.get("agentId") != self.private["agent_id"]:
            self.event("diagnostics", "unbound_native_caller", {"data_keys": list(data.get("data", {})), "parent_keys": list(parent)})
            raise HTTPException(403, "native agent provenance missing")
        row = self.db.one("SELECT * FROM cv_runs WHERE thread=? AND state IN ('running','waiting_approval') ORDER BY created DESC LIMIT 1", (parent.get("threadId"),))
        if not row:
            raise HTTPException(403, "no active authorized NOVA request for this native session")
        current = await self.agent()
        if current["activeVersionId"] != row["version"]:
            raise HTTPException(409, "release changed")
        payload = body.get("payload")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                raise HTTPException(400, "payload must be JSON")
        if not isinstance(payload, dict) or payload.get("action") not in {"write", "read", "list", "command", "verify"}:
            raise HTTPException(400, "unsupported runtime action")
        key = ':'.join(str(parent.get(k, '')) for k in ('agentId','threadId','runId','toolCallId'))
        checksum = digest(payload)
        with self.db.transaction() as con:
            receipt = con.execute('SELECT * FROM cv_tool_receipts WHERE key=?', (key,)).fetchone()
            if receipt:
                if receipt['digest'] != checksum:
                    raise HTTPException(409, 'native call payload changed')
                if receipt['state'] == 'done':
                    return json.loads(receipt['result'])
                raise HTTPException(409, 'operation outcome uncertain; reconcile before retry')
            con.execute("INSERT INTO cv_tool_receipts(key,run,digest,state) VALUES(?,?,?,'executing')", (key,row['id'],checksum))
        # IDs and permissions come from verified native execution metadata, never model arguments.
        if payload['action'] in {'write','command'}:
            previous=json.loads(row['result'])
            for name in ['verification','verification_summary','verification_cache_hit','preview_url','screenshot_url','artifacts']:previous.pop(name,None)
            self.db.x('UPDATE cv_runs SET result=? WHERE id=?',(json.dumps(previous),row['id']))
        value=(await self.verify(row['id'],inline=True) if payload['action']=='verify' else
            await self.worker({**payload, "project": row["project"], "run": row["id"]}))
        self.db.x("UPDATE cv_tool_receipts SET state='done',result=? WHERE key=?", (json.dumps(value),key))
        self.event(row["id"], "runtime", {"action": payload["action"], "path": payload.get("path"), "receipt": value})
        return value

    async def worker(self, body):
        r = await self.worker_client.post(self.private["worker_url"] + "/operate", json=body,
                                   headers={"X-Convergence-Key": self.private["tool_key"]})
        r.raise_for_status()
        return r.json()

    async def attach(self, pid, name, raw):
        if not self.db.one('SELECT id FROM cv_projects WHERE id=?',(pid,)):
            raise HTTPException(404,'unknown project')
        if not isinstance(name,str) or not name or len(name)>120 or any(c in name for c in '/\\\x00'):
            raise HTTPException(400,'invalid filename')
        if not raw or len(raw)>1024**2:
            raise HTTPException(413,'attachment limit: 1 MiB')
        aid=uuid.uuid4().hex;path='attachments/'+aid+'/'+name
        receipt=await self.worker({'project':pid,'run':'upload:'+aid,'action':'write_binary','path':path,'base64':base64.b64encode(raw).decode()})
        self.db.x('INSERT INTO cv_attachments VALUES(?,?,?,?,?,?,?)',(aid,pid,name,path,len(raw),receipt['sha256'],time.time()))
        return {'id':aid,'project_id':pid,'path':path,'sha256':receipt['sha256']}

    def approve(self, rid, aid, decision, source='nova'):
        row=self.get(rid)
        if row['state']!='waiting_approval' or rid in self.jobs or type(decision) is not bool:
            raise HTTPException(409,'no pending approval or invalid decision')
        if aid not in [p['id'] for p in row['result'].get('approvals',[])]:
            raise HTTPException(409,'approval mismatch')
        self.db.x("UPDATE cv_runs SET state='running',updated=? WHERE id=? AND state='waiting_approval'",(time.time(),rid))
        self.event(rid,'approval_decision',{'source':source,'id':aid,'approved':decision})
        self.spawn(rid,{}, {'id':aid,'approved':decision})
        return {'accepted':True}

    async def cancel(self,rid,source='nova'):
        row=self.get(rid)
        if row['state'] in TERMINAL:return {'state':row['state']}
        self.db.x("UPDATE cv_runs SET state='cancelled',updated=? WHERE id=?",(time.time(),rid))
        job=self.jobs.get(rid)
        if job:job.cancel()
        if hasattr(self,'capabilities'):await self.capabilities.cancel(rid)
        await self.worker({'project':row['project'],'run':rid,'action':'cancel'})
        self.event(rid,'cancelled',{'source':source})
        return {'state':'cancelled'}

    def grant(self,run,kind,data):
        token=secrets.token_urlsafe(32)
        self.db.x('INSERT INTO cv_grants VALUES(?,?,?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),run['project'],run['id'],kind,json.dumps(data),time.time()+24*3600))
        origin=self.private.get('preview_origin') or self.private.get('public_origin','https://nova-lab.vellurdigital.com')
        return origin+'/convergence/view/'+token+'/'

    async def verify(self,rid,inline=False):
        row=self.get(rid)
        allowed={'running','waiting_approval'} if inline else {'unverified','succeeded','failed'}
        if row['state'] not in allowed or (rid in self.jobs and not inline):
            raise HTTPException(409,'finish the agent run before independent verification')
        if not inline:self.db.x("UPDATE cv_runs SET state='verifying',updated=? WHERE id=?",(time.time(),rid))
        async def check():
            try:
                before=await self.worker({'project':row['project'],'run':rid,'action':'fingerprint'})
                bindings=self.library.bindings(row['project'])
                fingerprint=digest({'source':before['fingerprint'],'checker_schema':3,'library':bindings})
                old=self.db.one('SELECT result FROM cv_verifications WHERE project=? AND fingerprint=?',(row['project'],fingerprint))
                cached=old is not None
                if old:
                    facts=json.loads(old['result'])
                else:
                    facts=await self.worker({'project':row['project'],'run':rid,'action':'verify','library_bindings':bindings})
                    image=facts.pop('screenshot_base64',None)
                    if image:
                        folder=Path(self.private.get('data_dir','/data'))/'verification';folder.mkdir(exist_ok=True,mode=0o700)
                        png=base64.b64decode(image,validate=True)
                        if len(png)>4*1024**2:raise ValueError('screenshot too large')
                        (folder/(rid+'.png')).write_bytes(png)
                        facts['screenshot_id']=rid
                        facts['screenshot_sha256']=hashlib.sha256(png).hexdigest()
                    after=await self.worker({'project':row['project'],'run':rid,'action':'fingerprint'})
                    if after['fingerprint']!=before['fingerprint']:
                        facts['verified']=False;facts['source_unchanged']=False
                    if facts.get('verified') or previewable(facts):
                        self.db.x('INSERT OR REPLACE INTO cv_verifications VALUES(?,?,?)',(row['project'],fingerprint,json.dumps(facts)))
                result={**row['result'],'verification':facts,'verification_cache_hit':cached,
                        'verification_summary':'Independent NOVA browser gate: '+('passed' if facts.get('verified') else 'not verified')}
                if facts.get('verified') or previewable(facts):
                    result['preview_url']=self.grant(row,'preview',{**facts.get('manifest',{}),'__library_bindings__':bindings})+'index.html'
                    if facts.get('screenshot_id'):
                        result['screenshot_url']=self.grant(row,'screenshot',{'id':facts['screenshot_id'],'sha256':facts['screenshot_sha256']})+'screenshot.png'
                    result['artifacts']=[{'name':'index.html','url':result['preview_url']}]
                state=row['state'] if inline else ('succeeded' if facts.get('verified') else 'unverified')
                self.db.x('UPDATE cv_runs SET state=?,result=?,updated=? WHERE id=? AND state=?',(state,json.dumps(result),time.time(),rid,row['state'] if inline else 'verifying'))
                self.event(rid,'verification',{'passed':bool(facts.get('verified')),'cache_hit':cached,'fingerprint':fingerprint})
            except Exception as e:
                if not inline:self.db.x("UPDATE cv_runs SET state='unverified',updated=? WHERE id=? AND state='verifying'",(time.time(),rid))
                self.event(rid,'verification_unavailable',{'error':type(e).__name__})
            finally:
                if not inline:self.jobs.pop(rid,None)
        if inline:
            await check()
            result=self.get(rid)['result'].get('verification',{})
            return {k:v for k,v in result.items() if k not in ('screenshot_base64','screenshot_id')}
        self.jobs[rid]=asyncio.create_task(check())
        return {'accepted':True,'state':'verifying'}

    async def close(self):
        jobs = list(self.jobs.values())
        if hasattr(self,'capabilities'):jobs+=list(self.capabilities.jobs.values())
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        if self.worker_client is not self.client:await self.worker_client.aclose()
        await self.library.client.aclose()
        await self.client.aclose()


def register(app, ctrl, private):
    service = Convergence(ctrl.db, private)
    app.state.convergence = service
    auth = Auth(ctrl.db)

    def owner(request: Request):
        if not auth.session_valid(request.cookies.get(COOKIE)):
            got = request.headers.get("X-Vellur-Admin", "")
            if not got or not hmac.compare_digest(got, ctrl.env.admin_header_secret):
                raise HTTPException(401, "login required")
        if request.method != "GET" and request.headers.get("X-Vellur-Request") != "1":
            raise HTTPException(403, "request header required")
        origin = request.headers.get("origin")
        if origin and origin != ctrl.env.public_origin:
            raise HTTPException(403, "cross-origin request refused")

    @app.get(PREFIX + "/state", dependencies=[Depends(owner)])
    async def state():
        return {"projects": service.db.all("SELECT * FROM cv_projects ORDER BY created DESC"),
                "runs": [service.get(r["id"]) for r in service.db.all("SELECT id FROM cv_runs ORDER BY created DESC LIMIT 50")],
                "attachments": service.db.all('SELECT * FROM cv_attachments ORDER BY created DESC LIMIT 100'),
                "agent_id": private["agent_id"], "experimental": True}

    @app.get(PREFIX + '/services', dependencies=[Depends(owner)])
    async def services():
        return {'services': await service.services()}

    @app.post(PREFIX + '/services/{sid}/preflight', dependencies=[Depends(owner)])
    async def preflight(sid:str,body:dict):
        return await service.capabilities.preflight(body.get('project'),sid,body.get('inputs',{}))

    @app.post(PREFIX + '/services/{sid}/run', dependencies=[Depends(owner)], status_code=202)
    async def service_run(sid: str, body: dict, request: Request):
        selected = next((s for s in await service.services(refresh=True) if s['service_id'] == sid), None)
        if not selected:
            raise HTTPException(404, 'service not approved or release changed')
        inputs = body.get('inputs', {})
        schema = selected['input_schema']
        if not isinstance(inputs,dict) or set(inputs) - set(schema.get('properties',{})):
            raise HTTPException(400, 'unknown service inputs')
        for name, spec in schema.get('properties',{}).items():
            value = inputs.get(name)
            if name in schema.get('required',[]) and value is None:
                raise HTTPException(400, 'required input: '+name)
            if value is not None:
                types={'string':str,'boolean':bool,'number':(int,float),'integer':int}
                expected=types.get(spec.get('type'))
                if expected is None or not isinstance(value,expected) or spec.get('enum') and value not in spec['enum']:
                    raise HTTPException(400, 'invalid input: '+name)
                if isinstance(value,str) and len(value)>min(spec.get('maxLength',20000),20000):
                    raise HTTPException(400, 'input too long: '+name)
        pseudo={'id':'workflow:'+selected['workflow_id'],'activeVersionId':selected['live_version']}
        rid,fresh=service.admit({'project':body.get('project'),'message':json.dumps(inputs),'service':sid},request.headers.get('Idempotency-Key'),pseudo)
        if selected['input_schema'].get('x-nova-runtime'):
            if fresh:
                try:await service.capabilities.start(rid,sid,inputs,'owner-service:'+rid)
                except Exception:
                    service.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=? AND state='running'",(time.time(),rid))
                    service.event(rid,'capability_rejected',{'service':sid})
                    raise
            return service.get(rid)
        async def execute():
            try:
                # The URL is derived only from the verified published workflow's Webhook node.
                workflow=await service.n8n('GET','workflows/'+selected['workflow_id'])
                graph=workflow.get('activeVersion') or workflow
                triggers=[n for n in graph.get('nodes',[]) if n['type']=='n8n-nodes-base.webhook' and not n.get('disabled')]
                if len(triggers)!=1 or workflow['activeVersionId']!=selected['live_version']:
                    raise ValueError('unsupported service trigger or release drift')
                endpoint=triggers[0]['parameters']['path']
                r=await service.client.post(private['n8n_url']+'/webhook/'+endpoint,
                    json={**inputs,'project_id':body['project'],'request_id':rid},
                    headers={'X-Convergence-Key':private['tool_key']})
                r.raise_for_status()
                result={'text':json.dumps(r.json(),ensure_ascii=False),'approvals':[],'service':sid}
                service.db.x("UPDATE cv_runs SET state='succeeded',result=?,updated=? WHERE id=? AND state='running'",(json.dumps(result),time.time(),rid))
                service.event(rid,'service_completed',{'workflow':selected['workflow_id'],'version':selected['live_version']})
            except Exception as e:
                service.db.x("UPDATE cv_runs SET state='failed',updated=? WHERE id=? AND state='running'",(time.time(),rid))
                service.event(rid,'failed',{'error':type(e).__name__})
            finally:
                service.jobs.pop(rid,None)
        if fresh:
            service.jobs[rid]=asyncio.create_task(execute())
        return service.get(rid)

    @app.post(PREFIX + '/projects/{pid}/attachments', dependencies=[Depends(owner)])
    async def attachment(pid: int, request: Request):
        return await service.attach(pid,unquote(request.headers.get('X-File-Name','attachment.txt')),await request.body())

    @app.post(PREFIX + "/projects", dependencies=[Depends(owner)])
    async def project(body: dict):
        name = body.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise HTTPException(400, "invalid project name")
        cursor = service.db.x("INSERT INTO cv_projects(name,created) VALUES(?,?)", (name.strip(), time.time()))
        return {"id": cursor.lastrowid, "name": name.strip()}

    @app.get(PREFIX + '/projects/{pid}/files', dependencies=[Depends(owner)])
    async def files(pid: int):
        if not service.db.one('SELECT id FROM cv_projects WHERE id=?',(pid,)):
            raise HTTPException(404)
        return await service.worker({'project':pid,'run':'files','action':'list'})

    @app.post(PREFIX + "/runs", dependencies=[Depends(owner)], status_code=202)
    async def admit(body: dict, request: Request):
        rid, fresh = service.admit(body, request.headers.get("Idempotency-Key"), await service.agent())
        if fresh:
            service.spawn(rid, body)
        return service.get(rid)

    @app.get(PREFIX + "/runs/{rid}/events", dependencies=[Depends(owner)])
    async def events(rid: str, after: int = 0):
        service.get(rid)
        return {"events": [{**r, "data": json.loads(r["data"])} for r in service.db.all("SELECT * FROM cv_events WHERE run=? AND id>? ORDER BY id LIMIT 200", (rid, max(0, after)))]}

    @app.post(PREFIX + "/runs/{rid}/approval", dependencies=[Depends(owner)], status_code=202)
    async def approve(rid: str, body: dict):
        return service.approve(rid,body.get('id'),body.get('approved'))

    @app.post(PREFIX + "/runs/{rid}/cancel", dependencies=[Depends(owner)])
    async def cancel(rid: str):
        return await service.cancel(rid)

    @app.post(PREFIX+'/runs/{rid}/verify', dependencies=[Depends(owner)],status_code=202)
    async def verify(rid:str):
        return await service.verify(rid)

    @app.get('/convergence/view/{token}/{path:path}')
    async def shared(token:str,path:str,request:Request):
        grant=service.db.one('SELECT * FROM cv_grants WHERE hash=? AND expires>?',(hashlib.sha256(token.encode()).hexdigest(),time.time()))
        if not grant:raise HTTPException(404)
        data=json.loads(grant['data'])
        headers={'Content-Security-Policy':"sandbox allow-scripts allow-pointer-lock; default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; connect-src 'self'",'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Referrer-Policy':'no-referrer'}
        # Same-origin assets only on a dedicated static hostname with no owner APIs/cookies.
        preview_host=urlsplit(private.get('preview_origin','')).hostname
        if preview_host and request.url.hostname==preview_host:
            headers['Content-Security-Policy']=headers['Content-Security-Policy'].replace('sandbox allow-scripts ','sandbox allow-scripts allow-same-origin ')
        # Opaque sandboxed NOVA iframes fetch ESM with Origin: null. These are
        # capability-URL static assets only, without cookies or API access.
        if grant['kind']=='preview' and preview_host and request.url.hostname==preview_host and request.headers.get('origin')=='null':
            headers['Access-Control-Allow-Origin']='null'
            headers['Vary']='Origin'
        if grant['kind'] in ('screenshot','screenshot-model') and path=='screenshot.png':
            source=Path(private.get('data_dir','/data'))/'verification'/(data['id']+('.model.png' if grant['kind']=='screenshot-model' else '.png'))
            if not source.is_file():raise HTTPException(404)
            raw=source.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=data.get('sha256'):
                raise HTTPException(410,'Screenshot changed; request a fresh verified link')
            return Response(raw,media_type='image/png',headers=headers)
        if grant['kind']=='preview' and path.startswith('deps/'):
            try:source,meta=library_asset(data.get('__library_bindings__',[]),path)
            except (ValueError,OSError):raise HTTPException(404) from None
            from fastapi.responses import FileResponse
            mime='text/javascript' if source.suffix in ('.js','.mjs') else mimetypes.guess_type(str(source))[0] or 'application/octet-stream'
            headers['Content-Length']=str(meta['bytes'])
            return FileResponse(source,media_type=mime,headers=headers)
        if grant['kind']!='preview' or path not in data:raise HTTPException(404)
        try:artifact=await service.worker({'project':grant['project'],'run':'shared','action':'asset_chunk','path':path,'offset':0})
        except httpx.HTTPStatusError as error:
            # The workspace or file is gone (an owner cleanup): the link is dead, not a server fault.
            if 400<=error.response.status_code<500:raise HTTPException(410,'This preview is no longer available; its workspace was removed') from None
            raise
        if artifact['sha256']!=data[path]:raise HTTPException(410,'Preview changed; request a fresh verified link')
        async def chunks():
            part=artifact;offset=0
            while True:
                yield base64.b64decode(part['base64']);offset+=part['bytes']
                if offset>=part['total']:break
                part=await service.worker({'project':grant['project'],'run':'shared','action':'asset_chunk','path':path,'offset':offset,'tag':artifact['tag']})
                if not part['bytes']:raise RuntimeError('preview stream truncated')
        headers['Content-Length']=str(artifact['total'])
        return StreamingResponse(chunks(),media_type=('text/javascript' if Path(path).suffix in ('.js','.mjs') else mimetypes.guess_type(path)[0] or 'application/octet-stream'),headers=headers)

    @app.get(PREFIX + "/files/{project}/{path:path}", dependencies=[Depends(owner)])
    async def file(project: int, path: str):
        if not service.db.one("SELECT id FROM cv_projects WHERE id=?", (project,)):
            raise HTTPException(404)
        value = await service.worker({"project": project, "run": "read", "action": "artifact", "path": path})
        return Response(base64.b64decode(value['base64']) if 'base64' in value else value.get("content",''), media_type=mimetypes.guess_type(path)[0] or "text/plain",
                        headers={"Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'",
                                 "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @app.post("/convergence/internal/tool")
    async def tool(body: dict, request: Request):
        if not hmac.compare_digest(request.headers.get("X-Convergence-Key", ""), private["tool_key"]):
            raise HTTPException(401)
        return await service.tool(body)

    from .convergence_scopes import register as register_scopes
    register_scopes(app,service,owner)
    from .convergence_capabilities import register as register_capabilities
    register_capabilities(app,service)
    return service
