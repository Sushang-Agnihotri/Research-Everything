"""Search providers behind one interface: async fn(query, limit, opts) -> [{title,url,snippet,date,provider}]."""
import asyncio
import re
import xml.etree.ElementTree as ET

import httpx

from . import config, db, security


class SearchError(RuntimeError):
    pass


def _hit(provider, title, url, snippet="", date="", **extra):
    return {"provider": provider, "title": (title or url or "").strip(), "url": url, "snippet": (snippet or "").strip()[:500],
            "date": date or "", **extra}


async def _get(url, params=None, headers=None):
    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as c:
        r = await c.get(url, params=params, headers={"User-Agent": config.USER_AGENT, **(headers or {})})
    if r.status_code >= 400:
        raise SearchError(f"HTTP {r.status_code} from {url.split('/')[2]}")
    return r


async def duckduckgo(query, limit, opts):
    from ddgs import DDGS

    vertical = opts.get("vertical", "web")
    kw = {"max_results": limit, "region": opts.get("region") or "us-en"}
    if opts.get("timelimit"):
        kw["timelimit"] = opts["timelimit"]

    def work():
        d = DDGS()
        fn = {"web": d.text, "news": d.news, "images": d.images, "videos": d.videos}[vertical]
        return list(fn(query, **kw))

    rows = await asyncio.to_thread(work)
    return [_hit("duckduckgo", r.get("title"), r.get("href") or r.get("url") or r.get("content"),
                 r.get("body") or r.get("description"), r.get("date") or r.get("published"),
                 image=r.get("thumbnail") or "") for r in rows]


async def searxng(query, limit, opts):
    base = db.settings()["searxng_url"].rstrip("/")
    if not base:
        raise SearchError("Set the SearXNG URL in Settings")
    cat = {"web": "general", "news": "news", "images": "images", "videos": "videos"}[opts.get("vertical", "web")]
    params = {"q": query, "format": "json", "categories": cat}
    if opts.get("timelimit"):
        params["time_range"] = {"d": "day", "w": "week", "m": "month", "y": "year"}[opts["timelimit"]]
    if opts.get("language"):
        params["language"] = opts["language"]
    data = (await _get(f"{base}/search", params)).json()
    return [_hit("searxng", r.get("title"), r.get("url"), r.get("content"), r.get("publishedDate"))
            for r in data.get("results", [])[:limit]]


async def brave(query, limit, opts):
    key = security.get_secret("brave")
    if not key:
        raise SearchError("Add a Brave Search API key in Settings")
    kind = {"web": "web", "news": "news", "images": "images", "videos": "videos"}[opts.get("vertical", "web")]
    params = {"q": query, "count": min(limit, 20)}
    if opts.get("timelimit"):
        params["freshness"] = "p" + opts["timelimit"]
    data = (await _get(f"https://api.search.brave.com/res/v1/{kind}/search", params,
                       {"X-Subscription-Token": key, "Accept": "application/json"})).json()
    rows = data.get("web", {}).get("results", []) if kind == "web" else data.get("results", [])
    return [_hit("brave", r.get("title"), r.get("url"), r.get("description"), r.get("age")) for r in rows[:limit]]


async def openalex(query, limit, opts):
    data = (await _get("https://api.openalex.org/works", {"search": query, "per-page": min(limit, 50)})).json()
    out = []
    for w in data.get("results", []):
        inv = w.get("abstract_inverted_index") or {}
        words = sorted((pos, word) for word, ps in inv.items() for pos in ps)
        loc = w.get("primary_location") or {}
        out.append(_hit("openalex", w.get("display_name"), w.get("doi") or loc.get("landing_page_url") or w.get("id"),
                        " ".join(x for _, x in words), str(w.get("publication_year") or ""),
                        authors=[a["author"]["display_name"] for a in w.get("authorships", [])[:8]],
                        venue=(loc.get("source") or {}).get("display_name", ""), doi=(w.get("doi") or "").replace("https://doi.org/", ""),
                        citations=w.get("cited_by_count")))
    return out


async def crossref(query, limit, opts):
    data = (await _get("https://api.crossref.org/works", {"query": query, "rows": min(limit, 50)})).json()
    out = []
    for w in data["message"]["items"]:
        year = ((w.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        out.append(_hit("crossref", (w.get("title") or [""])[0], w.get("URL"), re.sub("<[^>]+>", " ", w.get("abstract", "")),
                        str(year or ""), authors=[f"{a.get('given', '')} {a.get('family', '')}".strip() for a in w.get("author", [])[:8]],
                        venue=(w.get("container-title") or [""])[0], doi=w.get("DOI", ""), citations=w.get("is-referenced-by-count")))
    return out


async def arxiv(query, limit, opts):
    r = await _get("https://export.arxiv.org/api/query", {"search_query": f"all:{query}", "max_results": min(limit, 50)})
    ns = {"a": "http://www.w3.org/2005/Atom"}
    text = lambda e, tag: " ".join((e.findtext(f"a:{tag}", "", ns)).split())
    return [_hit("arxiv", text(e, "title"), text(e, "id"), text(e, "summary"), text(e, "published")[:4],
                 authors=[a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)][:8], venue="arXiv preprint",
                 doi="", citations=None) for e in ET.fromstring(r.content).findall("a:entry", ns)]


async def semanticscholar(query, limit, opts):
    key = security.get_secret("semanticscholar")
    data = (await _get("https://api.semanticscholar.org/graph/v1/paper/search",
                       {"query": query, "limit": min(limit, 50), "fields": "title,url,abstract,year,authors,venue,externalIds,citationCount"},
                       {"x-api-key": key} if key else None)).json()
    return [_hit("semanticscholar", w.get("title"), w.get("url"), w.get("abstract"), str(w.get("year") or ""),
                 authors=[a["name"] for a in w.get("authors", [])[:8]], venue=w.get("venue", ""),
                 doi=(w.get("externalIds") or {}).get("DOI", ""), citations=w.get("citationCount")) for w in data.get("data", [])]


async def github(query, limit, opts):
    token = security.get_secret("github")
    data = (await _get("https://api.github.com/search/repositories", {"q": query, "per_page": min(limit, 50)},
                       {"Authorization": f"Bearer {token}"} if token else None)).json()
    return [_hit("github", r["full_name"], r["html_url"], r.get("description"), r["pushed_at"][:10], stars=r["stargazers_count"],
                 license=(r.get("license") or {}).get("spdx_id", "none"), language=r.get("language") or "",
                 archived=r.get("archived", False), forks=r.get("forks_count"), open_issues=r.get("open_issues_count"))
            for r in data.get("items", [])]


PROVIDERS = {"duckduckgo": duckduckgo, "searxng": searxng, "brave": brave}
SCHOLARLY = {"openalex": openalex, "crossref": crossref, "arxiv": arxiv, "semanticscholar": semanticscholar}
ALL = {**PROVIDERS, **SCHOLARLY, "github": github}


AD = re.compile(r"(bing\.com/aclick|duckduckgo\.com/y\.js|googleadservices|doubleclick\.net)")


def norm_url(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", (url or "").split("#")[0]).rstrip("/").lower()


async def search(queries, limit=10, opts=None, providers=None, log=lambda *_: None):
    """Run queries on providers, merge and de-duplicate. Raises only if everything failed."""
    opts = opts or {}
    names = [p for p in (providers or db.settings()["search_providers"]) if p in ALL] or ["duckduckgo"]
    seen, out, errors, ok = set(), [], [], 0
    for query in queries:
        if opts.get("site"):
            query = f"{query} site:{opts['site']}"
        for name in names:
            try:
                hits = await asyncio.wait_for(ALL[name](query, limit, opts), 40)
                ok += 1
            except Exception as e:  # one provider failing must not stop the others
                msg = f"{name}: {type(e).__name__}: {e}"[:200]
                if "No results" not in msg:
                    errors.append(msg)
                    log("warn", f"Search failed - {msg}")
                continue
            for h in hits:
                key = norm_url(h["url"])
                if h["url"] and h["url"].startswith("http") and not AD.search(h["url"]) and key not in seen:
                    seen.add(key)
                    out.append(h)
    if not ok and errors:
        raise SearchError("All search providers failed. " + errors[0])
    return out
