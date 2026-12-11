"""Expose only capability assets on a dedicated cookie-free static origin."""
from pathlib import Path
import json
import subprocess
import time

name='vision-preview.vellurdigital.com'
if '185.4.113.26' not in subprocess.check_output(['getent','ahostsv4',name],text=True):raise SystemExit('DNS does not point to this VPS')
snippet=Path('/etc/caddy/nova-convergence.caddy');before=snippet.read_bytes()
backup=Path('/var/backups/nova-n8n')/('vision-preview-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()))
backup.write_bytes(before);backup.chmod(0o600)
if name not in before.decode():
    snippet.write_bytes(before+('''
vision-preview.vellurdigital.com {
    @assets path /convergence/view/*
    handle @assets {
        reverse_proxy 127.0.0.1:3341 {
            header_up -Cookie
            header_up -Authorization
            header_up -X-Vellur-Admin
            header_up -X-Convergence-Key
            header_up -X-Convergence-Scope
            header_down -Set-Cookie
        }
    }
    handle {
        respond 404
    }
}
''').encode())
    try:
        subprocess.run(['sudo','-u','caddy','caddy','validate','--config','/etc/caddy/Caddyfile'],check=True,capture_output=True)
        subprocess.run(['systemctl','reload','caddy'],check=True)
    except Exception:
        snippet.write_bytes(before);subprocess.run(['systemctl','reload','caddy'],check=True);raise
p=Path('/opt/nova-convergence/private.json');settings=json.loads(p.read_text())
settings['preview_origin']='https://'+name;p.write_text(json.dumps(settings))
print('Dedicated static origin configured; private APIs and cookies are not forwarded')
