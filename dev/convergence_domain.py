"""Switch only the experimental host to owner-controlled DNS; preserve proxy rollback."""
from pathlib import Path
import subprocess,time

name='nova-lab.vellurdigital.com'
dns=subprocess.check_output(['getent','ahostsv4',name],text=True)
if '185.4.113.26' not in dns:
    raise SystemExit('DNS does not yet point to the VPS')
p=Path('/etc/caddy/nova-convergence.caddy');before=p.read_bytes()
backup=Path('/var/backups/nova-n8n')/('convergence-domain-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()))
backup.write_bytes(before);backup.chmod(0o600)
text=before.decode().replace('nova-convergence.185-4-113-26.sslip.io {',name+', nova-convergence.185-4-113-26.sslip.io {')
p.write_text(text)
try:
    subprocess.run(['sudo','-u','caddy','caddy','validate','--config','/etc/caddy/Caddyfile'],check=True,capture_output=True)
    subprocess.run(['systemctl','reload','caddy'],check=True)
except Exception:
    p.write_bytes(before);subprocess.run(['systemctl','reload','caddy'],check=True);raise
print('Owned experimental domain configured:',name)
