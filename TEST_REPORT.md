# Test report - 2026-12-22 (Windows 11, Python 3.11)

## Automated: `python -m pytest` - 46 passed
SSRF blocking and connect-time check, redirect allowlist, compression bomb, static path safety, login lockout, secrets encryption, extraction over a local site (404, robots.txt, invalid URL, missing field), company profile and duplicates, crawl and tables, page monitoring, quote verification (including an invented quote from a stubbed AI), failure and retry, document parsing (PDF, DOCX, XLSX, PPTX, CSV, corrupt, unsupported, too large), comparison, seven export formats, scheduling, AI provider failure, browser rendering.

Search and AI responses are stubbed in tests; the live checks below use real services.

## Live, real internet (`scripts/live_check.py` and the UI)
| Workflow | Result |
|---|---|
| Research | 9 quoted findings from 4 sources; several publishers returned 403 and were skipped |
| Company (manufacturer search) | 8 of 8 rows; some names still taken from page titles; location not confirmed for every row |
| Company (from the UI, 5) | 5 companies; all seven export formats downloaded |
| Academic | 21 publications |
| GitHub | 5 repositories |
| Product | few prices (1-2); many shops block automated reading |

## Manual
- All 13 screens load, no console errors, no sideways scroll at 375 px; dark theme checked.
- Fresh clone: `install.bat`, `start.bat`, `stop.bat` worked (this machine already had Python and Node).

## Continuous integration (GitHub-hosted clean machines)
Tests on Windows and Ubuntu; `install.bat`/`install.sh`, start, page check and stop on Windows, Ubuntu and macOS; Docker Compose build and health check. All passed on 2026-12-22.

## Not tested
- `update.bat` and `uninstall.bat`
- Real AI providers (no key or Ollama here); only the request/failure paths and stubbed answers
- OCR (Tesseract not installed); SearXNG and Brave (no server or key)
- Performance and load with hundreds of URLs or documents
