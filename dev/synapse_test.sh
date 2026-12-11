#!/usr/bin/env bash
set -euo pipefail
cp -a /src /tmp/checkout
cd /tmp/checkout
python3 -m venv --system-site-packages .venv
touch .venv/.ready
git init -q
git config user.name 'SYNAPSE regression'
git config user.email 'synapse@local'
export PYTHONDONTWRITEBYTECODE=1
bash dev/test.sh "$@"
