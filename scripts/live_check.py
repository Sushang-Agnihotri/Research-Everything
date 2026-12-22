"""Live smoke test against real websites (needs internet). Usage: python scripts/live_check.py"""
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("RE_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from re_app import db, research  # noqa: E402

CASES = {
    "research": {"query": "benefits and limits of heat pumps in cold climates", "limit": 8},
    "company": {"query": "solar panel manufacturers", "location": "Germany", "limit": 8},
    "academic": {"query": "battery degradation in electric vehicles", "limit": 8},
    "github": {"query": "web crawler python", "limit": 5},
    "product": {"query": "mechanical keyboard", "limit": 6},
}


class Ctx:
    title = "live"

    def log(self, level, msg):
        if level != "info":
            print("   ", level, msg[:150])

    def progress(self, p): pass
    def stage(self, n, p): pass
    def plan(self, p): pass


async def main(names):
    db.init()
    out = {}
    for name in names or CASES:
        start = time.time()
        try:
            r = await research.HANDLERS[name](CASES[name], Ctx())
            out[name] = r
            rows = sum(len(t["rows"]) for t in r["tables"])
            print(f"{name}: {time.time() - start:.0f}s findings={len(r['findings'])} rows={rows} sources={len(r['sources'])}")
        except Exception as e:
            print(f"{name}: FAILED {type(e).__name__}: {e}")
    Path(os.environ["RE_DATA_DIR"], "live.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(Path(os.environ["RE_DATA_DIR"], "live.json"))


if __name__ == "__main__":  # parser workers re-import this file
    asyncio.run(main(sys.argv[1:]))
