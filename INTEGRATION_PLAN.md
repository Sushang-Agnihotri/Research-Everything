# Integration plan
| Integration | How | Status |
|---|---|---|
| DuckDuckGo | `ddgs` library, no key | v0.1 (unofficial; may rate-limit) |
| SearXNG | JSON API at a user-set URL | v0.1 |
| Brave Search API | HTTPS, own key, see brave.com/search/api for limits and pricing | v0.1 |
| OpenAlex, Crossref, arXiv, Semantic Scholar | public APIs | v0.1 |
| GitHub search | REST API (unauthenticated limits are low; optional token) | v0.1 |
| Ollama / OpenAI-compatible / Anthropic / Gemini / Groq / OpenRouter | httpx adapter | v0.1 |
| Playwright | optional `pip install playwright` | v0.1 optional |
| Tesseract OCR | optional system install | v0.1 optional |
| Docling, Crawl4AI, Tauri desktop, PostgreSQL | - | roadmap |

New search provider: add an async function to `search.py` and register it in `PROVIDERS`. New job type: add a handler in `jobs.HANDLERS`.
