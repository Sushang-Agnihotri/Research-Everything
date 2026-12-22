#!/usr/bin/env sh
cd "$(dirname "$0")"
exec .venv/bin/python scripts/launcher.py stop
