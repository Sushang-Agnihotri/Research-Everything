import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("RE_DATA_DIR") or ROOT / "data")
UPLOADS = DATA / "uploads"
STATIC = ROOT / "frontend" / "dist"
VERSION = "0.1.0"
USER_AGENT = f"ResearchEverything/{VERSION} (self-hosted research tool)"

DEFAULTS = {
    "search_providers": ["duckduckgo"],
    "searxng_url": "",
    "ai_provider": "",  # empty = no AI, extractive mode
    "ai_model": "",
    "ai_fallback_provider": "",
    "ai_fallback_model": "",
    "task_models": {},  # {"plan"|"extract"|"write": "provider:model"}
    "ollama_url": "http://127.0.0.1:11434",
    "openai_url": "https://api.openai.com/v1",
    "max_pages": 40,
    "max_depth": 2,
    "concurrency": 4,
    "crawl_delay": 1.0,
    "request_timeout": 25,
    "max_file_mb": 40,
    "allowed_domains": [],
    "report_brand": "Research Everything",
}


def allow_private() -> bool:
    """Only for local development and tests: lets the crawler reach private addresses."""
    return os.getenv("RE_ALLOW_PRIVATE") == "1"


def ensure_dirs():
    UPLOADS.mkdir(parents=True, exist_ok=True)
