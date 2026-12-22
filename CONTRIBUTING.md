# Contributing
1. `install.bat` (or `python -m venv .venv`, install `backend/requirements.txt` and `pytest`, `npm ci` in `frontend/`).
2. Add a test in `backend/tests/` that fails without your change.
3. `python -m pytest` and `npm run build` must pass.

Easy first contributions: a search provider (one async function in `search.py`), a job type (handler in `research.py` plus a page), an export format (`reports.py`).

Rules: never invent data, keep a source URL for every value, respect robots.txt, add dependencies only when needed and with a compatible license.
