"""Exercise the shared facade and bearer links. Never print bearer URLs or credentials."""
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx


async def main():
    private=json.loads(Path('/run/private.json').read_text())
    base='http://127.0.0.1:8080'
    headers={'X-Vellur-Admin':private['admin_secret'],'X-Vellur-Request':'1'}
    evidence={}
    async with httpx.AsyncClient(base_url=base,headers=headers,timeout=150) as client:
        rid='e375bc4868e54994b8a1fca7cfe69804'
        for attempt in range(2):
            response=await client.post('/autopilot/api/convergence/runs/'+rid+'/verify',json={})
            response.raise_for_status()
            for _ in range(120):
                state=(await client.get('/autopilot/api/convergence/state')).json()
                run=next(r for r in state['runs'] if r['id']==rid)
                if run['state']!='verifying':break
                await asyncio.sleep(.5)
            assert run['state']=='succeeded', 'independent verification failed'
            if attempt==1:evidence['verification_cache_reused']=run['result']['verification_cache_hit'] is True
        async with httpx.AsyncClient(base_url=base,timeout=30) as public:
            path=urlsplit(run['result']['preview_url']).path
            preview=await public.get(path)
            evidence['preview_without_login']=preview.status_code==200 and 'CONVERGENCE_NATIVE_E2E' in preview.text
            image=await public.get(urlsplit(run['result']['screenshot_url']).path)
            evidence['screenshot_without_login']=image.status_code==200 and image.content.startswith(b'\x89PNG')
            denied=await public.get(path.rsplit('/',1)[0]+'/attachments/forbidden.png')
            evidence['grant_rejects_unlisted_file']=denied.status_code==404
            denied=await public.get('/autopilot/api/convergence/state')
            evidence['private_api_requires_login']=denied.status_code==401
            evidence['sandbox_csp']="sandbox allow-scripts" in preview.headers.get('content-security-policy','')
            evidence['no_referrer']=preview.headers.get('referrer-policy')=='no-referrer'
    evidence['passed']=all(evidence.values())
    print(json.dumps(evidence))
    raise SystemExit(0 if evidence['passed'] else 1)


asyncio.run(main())
