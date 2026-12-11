"""Telegram v2 compatibility transport over the SAME Convergence admission/runtime.

No classifier, agent, memory, budget loop or execution state machine lives here.
The legacy synchronous adapter must add polling before enabling this endpoint.
"""
import hmac
import json
import re
import time
from urllib.parse import unquote

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .convergence import TERMINAL


def register(app, service, private):
    db=service.db
    db.x('CREATE TABLE IF NOT EXISTS cv_channel_projects(channel TEXT,actor TEXT,project INTEGER NOT NULL,PRIMARY KEY(channel,actor))')
    db.x('CREATE TABLE IF NOT EXISTS cv_channel_refs(channel TEXT,external_id TEXT,run TEXT NOT NULL,PRIMARY KEY(channel,external_id))')

    def authorize(request):
        expected=private.get('synapse_key','')
        if not expected or not hmac.compare_digest(request.headers.get('X-Synapse-Token',''),expected):
            raise HTTPException(401,'service authentication required')

    def owner(actor):
        if str(actor)!=str(private.get('telegram_owner_id','')) or not private.get('telegram_owner_id'):
            raise HTTPException(403,'Telegram owner refused')

    def project(actor, requested=None):
        if requested is not None:
            if type(requested) is not int or not db.one('SELECT id FROM cv_projects WHERE id=?',(requested,)):
                raise HTTPException(404,'unknown project')
            db.x('INSERT INTO cv_channel_projects VALUES(?,?,?) ON CONFLICT(channel,actor) DO UPDATE SET project=excluded.project',('telegram',str(actor),requested))
            return requested
        row=db.one('SELECT project FROM cv_channel_projects WHERE channel=? AND actor=?',('telegram',str(actor)))
        if row:return row['project']
        with db.transaction() as con:
            row=con.execute('SELECT project FROM cv_channel_projects WHERE channel=? AND actor=?',('telegram',str(actor))).fetchone()
            if row:return row['project']
            pid=con.execute('INSERT INTO cv_projects(name,created) VALUES(?,?)',('Telegram · NOVA',time.time())).lastrowid
            con.execute('INSERT INTO cv_channel_projects VALUES(?,?,?)',('telegram',str(actor),pid))
            return pid

    def find(body):
        rid=body.get('job_id')
        if rid:
            if not isinstance(rid,str):raise HTTPException(400,'invalid job_id')
            row=db.one('SELECT run FROM cv_channel_refs WHERE channel=? AND run=?',('telegram',rid))
        else:
            row=db.one('SELECT run FROM cv_channel_refs WHERE channel=? AND external_id=?',('telegram',body.get('task_id','')))
        if not row:raise HTTPException(404,'unknown Telegram job')
        return service.get(row['run'])

    def response(run):
        terminal=run['state'] in TERMINAL
        complete=run['state']=='succeeded'
        status='COMPLETE' if complete else 'BLOCKED' if run['state'] in {'failed','cancelled','interrupted'} else 'PARTIAL'
        return {'contract_version':2,'job_id':run['id'],'project_id':run['project'],'state':run['state'],'terminal':terminal,
                'status':status,'status_marker':'STATUS: '+status,
                'status_reason':('Agent finished; independent verification is still required' if run['state']=='unverified' else run['state']),
                'report_summary':run['result'].get('text',''),'report_done':'','report_not_done':'' if complete else 'Execution/verification is not complete',
                'report_tests':run['result'].get('verification_summary',''),'preview_url':run['result'].get('preview_url',''),
                'preview_kind':'real' if run['result'].get('preview_url') else '',
                'screenshot_url':run['result'].get('screenshot_url',''),'screenshot_kind':'real' if run['result'].get('screenshot_url') else '',
                'artifacts':run['result'].get('artifacts',[]),'session_id':run.get('conversation') or '',
                'usage':'','executed_by':'convergence-native-n8n','approvals':run['result'].get('approvals',[]),
                'status_endpoint':'/synapse/internal/telegram-status','events_endpoint':'/synapse/internal/telegram-events'}

    @app.post('/synapse/internal/telegram-execute')
    async def execute(body:dict, request:Request):
        authorize(request);owner(body.get('chat_id'))
        action=body.get('action','execute')
        if action in ('status','events'):
            run=find(body)
            if action=='status':return response(run)
            after=body.get('after',0)
            if type(after) is not int or after<0:raise HTTPException(400,'invalid cursor')
            rows=db.all('SELECT * FROM cv_events WHERE run=? AND id>? ORDER BY id LIMIT 200',(run['id'],after))
            # Transport receives progress facts, not raw source code or unrestricted tool output.
            return {'job_id':run['id'],'state':run['state'],'terminal':run['state'] in TERMINAL,
                    'events':[{'id':r['id'],'kind':r['kind'],'created':r['created'],
                        'data':{k:v for k,v in json.loads(r['data']).items() if k in ('action','path','text','error','approval_count')}} for r in rows]}
        if action in ('cancel','approve_execution'):
            run=find(body)
            if action=='cancel':
                await service.cancel(run['id'],'telegram')
                return response(service.get(run['id']))
            aid=body.get('approval_id');decision=body.get('approved')
            service.approve(run['id'],aid,decision,'telegram')
            return JSONResponse(response(service.get(run['id'])),status_code=202)
        if action not in ('execute','revise'):raise HTTPException(400,'unsupported action')
        external=body.get('task_id')
        if not isinstance(external,str) or not re.fullmatch(r'tg-[0-9]+-'+re.escape(str(private['telegram_owner_id'])),external):
            raise HTTPException(400,'invalid Telegram task identity')
        message=body.get('request')
        if not isinstance(message,str) or not message.strip():raise HTTPException(400,'request text required')
        # Refuse metadata-only "attachments" rather than pretend the image was seen.
        if body.get('attachment_kind','none')!='none' and not body.get('attachment_ids'):
            raise HTTPException(422,'Upload the actual binary to telegram-attachment and pass attachment_ids before execution')
        pid=project(body['chat_id'],body.get('project_id'))
        common={'project':pid,'message':message}
        if action=='revise':
            parent=db.one('SELECT run FROM cv_channel_refs WHERE channel=? AND external_id=?',('telegram',body.get('parent_task_id','')))
            if not parent:raise HTTPException(404,'parent Telegram task not found')
            prior=service.get(parent['run'])
            if prior['project']!=pid:raise HTTPException(409,'revision project mismatch')
            common['revision_of']=prior['id']
        for aid in body.get('attachment_ids',[]):
            if not db.one('SELECT id FROM cv_attachments WHERE id=? AND project=?',(aid,pid)):
                raise HTTPException(403,'attachment does not belong to project')
        if body.get('attachment_ids'):common['attachment_ids']=body['attachment_ids']
        rid,fresh=service.admit(common,'telegram:'+external,await service.agent())
        db.x('INSERT INTO cv_channel_refs VALUES(?,?,?) ON CONFLICT(channel,external_id) DO NOTHING',('telegram',external,rid))
        if fresh:service.spawn(rid,common)
        return JSONResponse(response(service.get(rid)),status_code=202 if service.get(rid)['state'] not in TERMINAL else 200)

    @app.post('/synapse/internal/telegram-status')
    async def status(body:dict, request:Request):
        return await execute({**body,'action':'status'},request)

    @app.post('/synapse/internal/telegram-events')
    async def events(body:dict, request:Request):
        return await execute({**body,'action':'events'},request)

    @app.post('/synapse/internal/telegram-attachment')
    async def upload(request:Request):
        authorize(request);actor=request.headers.get('X-Telegram-Owner');owner(actor)
        pid=project(actor)
        name=unquote(request.headers.get('X-File-Name','reference'))
        return await service.attach(pid,name,await request.body())
