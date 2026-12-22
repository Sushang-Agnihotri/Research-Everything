# License audit

Project license: **MIT**. No third-party source code is copied into this repository.

## Runtime dependencies (PyPI metadata, 2026-12-22)
| Package | License |
|---|---|
| fastapi, pydantic, python-docx, openpyxl, python-pptx, beautifulsoup4, pdfplumber, rapidfuzz, ddgs | MIT |
| uvicorn, httpx, pypdf, lxml, reportlab | BSD |
| trafilatura, python-multipart | Apache-2.0 |
| cryptography | Apache-2.0 OR BSD-3 |
| pillow | MIT-CMU |

Frontend: React, Vite, Tailwind CSS (MIT), lucide-react (ISC).

Optional, not installed by default: playwright (Apache-2.0), pytesseract + Tesseract (Apache-2.0).

## Deliberately excluded
PyMuPDF (AGPL), Firecrawl (AGPL), Dify and Open WebUI (restricted licenses). SearXNG (AGPL) is only called over HTTP as a separately run service.

Transitive dependencies have not been individually audited. Run `pip-licenses` and `license-checker` before a public release.
