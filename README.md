# Research Everything

**Search anything. Research everything. Know more.**

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml) ![License: MIT](https://img.shields.io/badge/license-MIT-0f6b5f)

A free, self-hosted research workspace. Type what you want to find out; it searches the web, reads the pages, pulls out the facts **with the quote and link they came from**, says what it could not find, and exports the result to Excel, PDF, Word and more. It works with no API key; add a local or cloud AI model for written answers.

```
you ──> plan ──> search ──> read pages ──> check quotes ──> report + spreadsheet
```

![Research results with sources and evidence](docs/screenshots/research.png)

| Dashboard | Company intelligence |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Company intelligence](docs/screenshots/company.png) |

## Get it
Download the ZIP from the green **Code** button on GitHub, or `git clone` this repository.

## Install on Windows 11
1. Install [Python 3.11+](https://python.org) and [Node.js 20+](https://nodejs.org) if you do not have them.
2. Double-click `install.bat`.
3. Double-click `start.bat`. The app opens at http://localhost:8790.

`stop.bat`, `update.bat` and `uninstall.bat` do what they say.

**Linux / macOS:** install Python 3.11+ and Node.js 20+, then `./install.sh` and `./start.sh`.

**Docker:** `docker compose up -d --build`, then open http://localhost:8790.

## What it does
| Area | What you get |
|---|---|
| AI research | Search plan, sources read, findings with evidence and confidence labels |
| Web search | Web, news, images, videos; date, region and domain filters |
| Company intelligence | Websites, emails, phones, addresses, GSTIN/CIN as published; duplicates merged; Excel export |
| Data extractor | Your columns from up to 500 URLs; saved templates; missing and duplicate markers |
| Website crawler | Sitemap, links, text, contacts, tables |
| Product research | Prices with source and date seen |
| Academic and GitHub | OpenAlex, Crossref, arXiv, Semantic Scholar, GitHub; bibliography |
| Documents | PDF, DOCX, XLSX, PPTX, CSV, TXT, images; ask, summarize, compare, with page references |
| Scheduling | Daily, weekly, monthly or every N minutes; new results flagged; page and price change alerts |
| Exports | PDF, DOCX, XLSX, CSV, Markdown, HTML, JSON |

## Providers
- **Search:** DuckDuckGo (no key, unofficial, may rate-limit), SearXNG (your own server), Brave Search API (your key; paid or limited).
- **AI (optional):** Ollama, any OpenAI-compatible server (llama.cpp, LM Studio), OpenAI, Anthropic, Gemini, Groq, OpenRouter. Cloud APIs cost money and have limits. No model is downloaded without you asking.

## Example workflows
- *Suppliers:* Company intelligence → "solar panel manufacturers", location "Germany", 20 → download XLSX.
- *Bulk extraction:* Data extractor → paste URLs → `company name, product, location, email`.
- *Literature:* Academic research → topic → download DOCX with bibliography.
- *Watch a page or price:* Scheduled research → "Watch a web page" or "Watch a price" → you are notified only when it changes.

## How much to trust it
Labels mean: **authoritative** (government or academic domain), **multiple** (2+ independent domains), **single**, **unverified** (quote not found on the page), **conflicting**. A label says where a statement was found, not that it is true. Company details are what companies publish, not registry verification.

## Optional extras
- Pages that need JavaScript: `.venv\Scripts\pip install playwright` (uses the Edge already on Windows).
- OCR for scans and images: install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki), then `.venv\Scripts\pip install pytesseract`.

## Security and privacy
Listens on this computer only. Data stays in `data/`. API keys are encrypted (Windows DPAPI). To expose it on a network, set `APP_PASSWORD` and `RE_ALLOWED_HOSTS` and put HTTPS in front. See SECURITY.md.

## Troubleshooting
| Problem | Fix |
|---|---|
| Port already used | Set `RE_PORT=8791` in `.env` |
| "All search providers failed" | Wait a few minutes, or enable SearXNG / Brave in Settings |
| Many pages "HTTP 403" or "robots.txt" | The site refuses automated reading; this is respected |
| Server will not start | Read `data/server.log` |

## Known limitations
Single user; SQLite; no built-in HTTPS; extraction without AI is limited to contacts, titles, descriptions, addresses and `Label: value` lines; search quality depends on the provider; Hindi shaping in PDFs is basic. See ROADMAP.md.

## Development
```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest
cd frontend && npm run dev
```
Architecture: ARCHITECTURE.md. Adding providers: INTEGRATION_PLAN.md. MIT licensed.
