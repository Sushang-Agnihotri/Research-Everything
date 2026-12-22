#!/usr/bin/env sh
# Linux / macOS installer. Needs Python 3.11+ and Node.js 20+.
set -eu
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Install Python 3.11 or newer first."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is required."; exit 1; }
command -v npm >/dev/null || { echo "Install Node.js 20 or newer first."; exit 1; }
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q --disable-pip-version-check -r backend/requirements.txt
(cd frontend && npm ci --no-audit --no-fund && npm run build)
umask 077  # keys and research are for this user only
[ -f .env ] || cp .env.example .env
mkdir -p data
chmod 600 .env
chmod 700 data
echo "Installed. Run ./start.sh to open the app."
