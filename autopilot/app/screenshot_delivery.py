"""Deterministic small PNGs for native n8n file/image transport. No model calls."""
import hashlib
import io
import json
import math
from pathlib import Path
import time

from PIL import Image, ImageOps

LONG_EDGE = 512  # Below the 768 ceiling; one 512px tile, lower recurring context cost.


def thumbnail(raw):
    if len(raw) > 4*1024**2:
        raise ValueError('screenshot exceeds existing screenshot limit')
    with Image.open(io.BytesIO(raw)) as original:
        if original.format != 'PNG' or original.width*original.height > 8_000_000:
            raise ValueError('invalid browser-gate PNG')
        image=ImageOps.exif_transpose(original).convert('RGB')
        image.thumbnail((LONG_EDGE,LONG_EDGE),Image.Resampling.LANCZOS)
        output=io.BytesIO();image.save(output,format='PNG',optimize=True)
        data=output.getvalue()
        return data,{'px_size':{'width':image.width,'height':image.height},'bytes':len(data),
                     'image_sha256':hashlib.sha256(data).hexdigest(),
                     'tokens_estimate':max(255,math.ceil(image.width*image.height/750)),
                     'tokens_estimate_basis':'one 512px image tile; provider-specific estimate, not billed usage',
                     'anthropic_tokens_estimate':math.ceil(image.width*image.height/750)}


class ScreenshotDelivery:
    def __init__(self,service):
        self.service=service
        service.db.x('CREATE TABLE IF NOT EXISTS cv_screenshot_observations(principal TEXT NOT NULL,project INTEGER NOT NULL,sha TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(principal,project))')
        self.models=json.loads((Path(__file__).parent/'image-capabilities.json').read_text())

    async def receipt(self,row,facts,attach=True,principal=None,model=None):
        sid=facts.get('screenshot_id');sha=facts.get('screenshot_sha256')
        if not sid or not sha:
            return {}
        if not isinstance(sid,str) or not __import__('re').fullmatch(r'[0-9a-f]{32}',sid):
            raise ValueError('invalid screenshot ID')
        directory=Path(self.service.private.get('data_dir','/data'))/'verification'
        raw=(directory/(sid+'.png')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=sha:
            raise ValueError('original screenshot changed')
        small,meta=thumbnail(raw)
        small_id=meta['image_sha256']
        path=directory/(small_id+'.model.png')
        if not path.exists():
            temporary=directory/(small_id+'.tmp');temporary.write_bytes(small);temporary.replace(path)
        previous=self.service.db.one('SELECT sha FROM cv_screenshot_observations WHERE principal=? AND project=?',(principal,row['project'])) if principal else None
        changed=not previous or previous['sha']!=sha
        if attach and principal:
            self.service.db.x('INSERT INTO cv_screenshot_observations VALUES(?,?,?,?) ON CONFLICT(principal,project) DO UPDATE SET sha=excluded.sha,created=excluded.created',
                              (principal,row['project'],sha,time.time()))
        candidates=[model,model.split('/',1)[1] if isinstance(model,str) and '/' in model else None]
        supports=next((self.models[key] for key in candidates if key in self.models),False)
        viewport=next(iter((facts.get('report') or {}).get('viewports') or []),{})
        url=self.service.grant(row,'screenshot-model',{'id':small_id,'sha256':small_id})+'screenshot.png'
        return {'screenshot_id':sid,'screenshot_sha256':sha,
                'screenshot_image':{'schema':'nova.screenshot.v1',**meta,'viewport':{key:viewport[key] for key in ('name','width','height','mobile') if key in viewport},
                   'attach_requested':attach,'changed':bool(changed),'model_supports_images':bool(supports),
                   'file_name':'nova-verify-'+small_id+'.png','mime_type':'image/png','download_url':url,
                   'model':model,'registration':'native n8n AgentFileBridge'}}
