#!/usr/bin/env bash
# Start the staging preview of the dashboard on $PORT (see dev/preview_server.py). Used by VELLUR's Live Preview
# through .vellur/preview.json and usable by hand. Creates a private Python environment on first use.
set -euo pipefail
cd "$(dirname "$0")/.."
. dev/env.sh
# A fresh task workspace has source files only. Build the dashboard before opening the HTTP port.
(
	flock 9
	if [ ! -f autopilot/app/static/react/index.html ]; then
		cd frontend
		[ -d node_modules ] || npm ci --no-audit --no-fund
		npm run build
	fi
) 9> "${TMPDIR:-/tmp}/vellur-preview-build-$(pwd | cksum | cut -d' ' -f1).lock"
exec "$VENV/bin/python" dev/preview_server.py
