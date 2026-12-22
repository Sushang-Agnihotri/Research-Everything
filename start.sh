#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] && [ -f frontend/dist/index.html ] || ./install.sh
umask 077
exec .venv/bin/python scripts/launcher.py "$@"
