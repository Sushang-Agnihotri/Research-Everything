# Repository research

Metadata read from the GitHub API on 2026-12-22 (license, stars, last push, archived). Functionality notes are from general knowledge of each project, not a code audit.

| Repo | License | Stars | Last push | Decision |
|---|---|---|---|---|
| langgenius/dify | Modified Apache-2.0 (multi-tenant and logo restrictions) | 163k | 2026-12-22 | Not used: full platform, licence restrictions |
| open-webui/open-webui | Open WebUI License (branding clause) | 161k | 2026-12-21 | Not used: chat UI, licence restrictions |
| NousResearch/hermes-agent | Non-standard (GitHub: NOASSERTION) | 275k | 2026-12-22 | Not used |
| crewAIInc/crewAI | MIT | 62k | 2026-12-22 | Not used: our pipeline is deterministic, an agent framework adds weight |
| microsoft/autogen | CC-BY-4.0 (repo), **archived** | 62k | 2026-11-12 | Not used |
| Significant-Gravitas/AutoGPT | Mixed (NOASSERTION) | 188k | 2026-12-22 | Not used |
| searxng/searxng | AGPL-3.0 | 40k | 2026-12-22 | **Optional external service** over its HTTP JSON API |
| brave/brave-search | repository not found (404) | - | - | Use the Brave Search **API** (paid/limited, own key) |
| firecrawl/firecrawl | AGPL-3.0 | 222k | 2026-12-22 | Not used (AGPL, heavy stack) |
| unclecode/crawl4ai | Apache-2.0 | 89k | 2026-12-18 | Not used in v0.1: httpx + trafilatura + optional Playwright is lighter |
| browser-use/browser-use | MIT | 124k | 2026-12-21 | Not used: LLM-driven browsing is slow and risky on untrusted pages |
| microsoft/playwright | Apache-2.0 | 103k | 2026-12-22 | **Optional** (dynamic pages) |
| yt-dlp/yt-dlp | Unlicense | 217k | 2026-12-22 | Not used: transcripts raise site-terms questions; roadmap |
| scrapy/scrapy | BSD-3 | 65k | 2026-12-16 | Not used: Twisted reactor complicates an asyncio app |
| microsoft/markitdown | MIT | 203k | 2026-12-14 | Not used: we need page-level references, so we parse directly |
| apache/tika | Apache-2.0 | 4k | 2026-12-21 | Not used: needs Java |
| pandas-dev/pandas | BSD-3 | 50k | 2026-12-22 | Not used: openpyxl + csv are enough |
| Unstructured-IO/unstructured | Apache-2.0 | 16k | 2026-12-22 | Not used: heavy dependencies |
| docling-project/docling | MIT | 72k | 2026-12-22 | Roadmap: better layout/OCR, needs ML models |
| ollama/ollama | MIT | 191k | 2026-12-22 | **Supported provider** (external) |
| ggml-org/llama.cpp | MIT | 140k | 2026-12-22 | Supported through its OpenAI-compatible server |
| BerriAI/litellm | MIT outside `enterprise/` | 65k | 2026-12-22 | Not used: a small httpx adapter covers our providers |
| langfuse/langfuse | MIT outside `ee/` | 38k | 2026-12-22 | Not used: local usage table instead |
