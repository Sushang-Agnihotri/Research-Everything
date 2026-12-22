# Architecture

A modular monolith: one Python process serves the API and the built web UI.

```
React + Vite + Tailwind  (static files)
          |  /api (same origin)
FastAPI ── api.py ── auth / host / CSRF checks
          |
   jobs.py (asyncio queue, persisted)  <── scheduler.py
          |
   research / company / extract / crawl / product / scholar / docqa
          |
 search.py      fetch.py (SSRF guard, robots, delay, cache)    ai.py
 DDG, SearXNG,  httpx + trafilatura, optional Playwright       Ollama, OpenAI-compatible,
 Brave, APIs                                                   Anthropic, Gemini
          |
   verify.py (evidence + confidence)  ->  reports.py (MD HTML PDF DOCX XLSX CSV JSON)
          |
   SQLite (WAL + FTS5), files in data/
```

## Decisions
- **SQLite only** in v0.1. PostgreSQL is roadmap.
- **No Redis/Celery**: a single local user does not need a broker.
- **AI is optional.** Without a model, research is extractive (real sentences from real pages).
- **One result shape** (`summary, findings, tables, sources, limitations, method`) feeds the UI and every exporter.

## Verification
A finding keeps its evidence quote. The quote must be found in the fetched page text, otherwise it is `unverified`. Labels: authoritative (government/academic domain), multiple (2+ independent domains), single, unverified, conflicting, not found. No percentages.

## Trust boundary
Web pages and documents are untrusted. The model has no tools, sees page text inside data delimiters, returns JSON only, and its claims are checked against the source text.
