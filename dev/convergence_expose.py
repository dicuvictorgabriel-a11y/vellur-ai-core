"""Add only the experimental host, preserving backup/validate/reload/restore."""
from pathlib import Path
import subprocess
import time

target = Path('/etc/caddy/Caddyfile')
snippet = Path('/etc/caddy/nova-convergence.caddy')
before = target.read_bytes()
stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
backup = Path('/var/backups/nova-n8n') / ('Caddyfile.before-convergence-' + stamp)
backup.write_bytes(before)
backup.chmod(0o600)
if snippet.exists():
    raise SystemExit('Existing CONVERGENCE proxy config preserved; inspect instead of overwriting')
snippet.write_text('''nova-convergence.185-4-113-26.sslip.io {
    @internal path /convergence/internal/* /synapse/internal/*
    respond @internal 404
    request_body {
        max_size 12MB
    }
    reverse_proxy 127.0.0.1:3341 {
        header_up -X-Vellur-Admin
        header_up -X-Convergence-Key
    }
}
''')
snippet.chmod(0o644)
target.write_bytes(before + b'\n# CONVERGENCE experimental only\nimport /etc/caddy/nova-convergence.caddy\n')
try:
    subprocess.run(['sudo', '-u', 'caddy', 'caddy', 'validate', '--config', str(target)], check=True, capture_output=True)
    subprocess.run(['systemctl', 'reload', 'caddy'], check=True)
except Exception:
    target.write_bytes(before)
    snippet.unlink(missing_ok=True)
    subprocess.run(['systemctl', 'reload', 'caddy'], check=True)
    raise
print('Experimental HTTPS route added; backup:', backup.name)
