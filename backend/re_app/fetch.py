"""Polite, guarded page fetching: SSRF checks on every hop, robots.txt, per-host delay, size cap, cache."""
import asyncio
from html import escape
import io
import json
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura
from bs4 import BeautifulSoup

from . import config, db, security

MAX_BYTES = 8_000_000
CACHE_SECONDS = 6 * 3600
_robots: dict = {}
_next_slot: dict = {}


class FetchError(RuntimeError):
    pass


async def _wait_turn(host):
    delay = max(0.0, float(db.settings()["crawl_delay"]))
    now = time.monotonic()
    slot = max(now, _next_slot.get(host, 0))
    _next_slot[host] = slot + delay
    await asyncio.sleep(slot - now)


def _check_domain(url):
    allowed = db.settings()["allowed_domains"]
    host = urlsplit(url).hostname or ""
    if allowed and not any(host == d or host.endswith("." + d) for d in allowed):
        raise FetchError("Domain is not in your allowed list")


async def _read_body(r) -> bytes:
    """Read with a hard cap on the decompressed size, so a small compressed reply cannot exhaust memory."""
    encoding = r.headers.get("content-encoding", "").strip().lower()
    if encoding not in ("", "identity", "gzip", "x-gzip", "deflate"):
        raise FetchError(f"Unsupported content encoding {encoding}")
    unzip = zlib.decompressobj(47) if encoding not in ("", "identity") else None
    body = bytearray()
    received = 0
    async for block in r.aiter_raw():
        received += len(block)
        if received > MAX_BYTES:
            raise FetchError("Page is larger than 8 MB")
        if unzip:
            try:
                block = unzip.decompress(block, MAX_BYTES + 1 - len(body))
            except zlib.error as e:
                raise FetchError("Invalid compressed response") from e
        body += block
        if len(body) > MAX_BYTES:
            raise FetchError("Page is larger than 8 MB")
        if unzip and unzip.eof:
            break  # ignore anything sent after the compressed stream
    return bytes(body)


async def _download(client, url):
    """Download with an overall deadline: per-read timeouts alone never stop a slow drip."""
    try:
        async with asyncio.timeout(db.settings()["request_timeout"] * 3):
            return await _follow(client, url)
    except TimeoutError as e:
        raise FetchError("Request timed out") from e


async def _follow(client, url):
    """Follow redirects by hand so every hop is validated."""
    for _ in range(6):
        await security.check_url(url)
        _check_domain(url)
        async with client.stream("GET", url) as r:
            if r.is_redirect and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                continue
            return url, r.status_code, r.headers.get("content-type", ""), await _read_body(r), r.charset_encoding
    raise FetchError("Too many redirects")


def _client():
    return httpx.AsyncClient(transport=security.GuardedTransport(), timeout=db.settings()["request_timeout"], follow_redirects=False,
                             headers={"User-Agent": config.USER_AGENT, "Accept-Language": "en", "Accept-Encoding": "gzip, deflate"})


async def allowed_by_robots(url: str) -> bool:
    p = urlsplit(url)
    root = f"{p.scheme}://{p.netloc}"
    if root not in _robots:
        rp = RobotFileParser()
        try:
            async with _client() as c:
                _, status, _, body, _ = await _download(c, root + "/robots.txt")
            if status >= 500:
                rp.disallow_all = True
            elif status >= 400:
                rp.allow_all = True
            else:
                rp.parse(body.decode("utf-8", "replace").splitlines())
        except (httpx.HTTPError, FetchError):
            rp.allow_all = True
        _robots[root] = rp
    return _robots[root].can_fetch(config.USER_AGENT, url)


def _decode(body, charset):
    for enc in (charset, "utf-8", "cp1252"):
        try:
            return body.decode(enc)
        except (TypeError, LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


def parse_html(url: str, html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    meta = lambda *names: next((t.get("content", "").strip() for n in names
                                for t in [soup.find("meta", attrs={"name": n}) or soup.find("meta", attrs={"property": n})] if t), "")
    title = (soup.title.get_text(strip=True) if soup.title else "") or meta("og:title")
    jsonld = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
            jsonld.extend(data if isinstance(data, list) else data.get("@graph", [data]))
        except (ValueError, AttributeError):
            pass
    tables = []
    for t in soup.find_all("table")[:10]:
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in t.find_all("tr")[:300]]
        rows = [r for r in rows if any(r)]
        if len(rows) > 1 and max(map(len, rows)) > 1:
            tables.append(rows)
    links = []
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        if href.startswith("http"):
            links.append(href)
    price_tag = soup.find(attrs={"property": "product:price:amount"}) or soup.find(attrs={"property": "og:price:amount"}) \
        or soup.find(attrs={"itemprop": "price"})
    price = ""
    if price_tag:
        amount = (price_tag.get("content") or price_tag.get_text(strip=True))[:30]
        currency = soup.find(attrs={"property": "product:price:currency"}) or soup.find(attrs={"property": "og:price:currency"}) \
            or soup.find(attrs={"itemprop": "priceCurrency"})
        if any(c.isdigit() for c in amount):
            price = f"{currency.get('content', '') if currency else ''} {amount}".strip()
    contacts = [a["href"] for a in soup.find_all("a", href=True) if a["href"].startswith(("mailto:", "tel:"))]
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    visible = soup.get_text("\n", strip=True)
    main = trafilatura.extract(html, include_tables=True, favor_recall=True) or visible
    return {"title": title, "description": meta("description", "og:description"), "published": meta("article:published_time", "date"), "site_name": meta("og:site_name"),
            "text": main[:200_000], "full_text": visible[:200_000], "links": list(dict.fromkeys(links))[:600],
            "price_meta": price, "contacts": contacts, "jsonld": jsonld[:40], "tables": tables}


def _origin(url):
    try:
        u = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    return u.scheme, u.raw_host.lower(), u.port  # punycode host; default ports become None


RENDER_SECONDS = 90


async def _render(url):
    try:
        async with asyncio.timeout(RENDER_SECONDS):
            return await _render_page(url)
    except TimeoutError as e:
        raise FetchError("Rendering the page took too long") from e


async def _render_page(url):
    """Run the page's scripts in a browser that has no network of its own.

    Every request is answered by our guarded client; anything that slips past interception
    (redirects, WebSockets, preconnects) hits a dead proxy, loopback included.
    """
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError as e:
        raise FetchError("Dynamic rendering needs Playwright (see README)") from e

    documents = []  # main-frame documents actually served, in order
    redirect = None  # where the main frame has to be sent instead
    async with _client() as client, async_playwright() as p:
        options = {"chromium_sandbox": True,  # hostile pages: never run the renderer unsandboxed
                   "proxy": {"server": "http://127.0.0.1:9", "bypass": "<-loopback>"},
                   "args": ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]}
        try:
            browser = await p.chromium.launch(**options)
        except Error:
            try:
                browser = await p.chromium.launch(channel="msedge", **options)  # ships with Windows
            except Error as e:
                raise FetchError("No sandboxed browser is available (see README)") from e

        page = None

        async def serve(route):
            nonlocal redirect
            request = route.request
            try:
                if request.method != "GET":
                    return await route.abort()
                got, status, ctype, body, _ = await _download(client, request.url)
                if request.is_navigation_request() and page and request.frame == page.main_frame:
                    if got != request.url:
                        # never show one site's content under another's address: navigate there instead
                        redirect = got
                        return await route.abort()
                    documents.append(got)
                await route.fulfill(status=status, body=body, headers={"content-type": ctype or "text/html",
                                                                       "access-control-allow-origin": "*"})
            except (security.UnsafeURL, FetchError, httpx.HTTPError, Error):
                await route.abort()

        try:
            ctx = await browser.new_context(user_agent=config.USER_AGENT, service_workers="block")
            await ctx.route("**/*", serve)
            await ctx.route_web_socket("**/*", lambda ws: ws.close())
            target = url
            for _ in range(6):
                redirect = None
                if page:
                    await page.close()  # an aborted navigation would interrupt the next one
                page = await ctx.new_page()
                page.on("popup", lambda popup: asyncio.ensure_future(popup.close()))
                try:
                    await page.goto(target, wait_until="networkidle", timeout=45000)
                except Error:
                    if not redirect:
                        raise
                if not redirect:
                    break
                target = redirect
            else:
                raise FetchError("Too many redirects")
            # Ask the browser itself (not page scripts) which document and origin are showing,
            # before and after reading the content, and reject any change in between.
            cdp = await ctx.new_cdp_session(page)

            async def committed():
                frame = (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]
                return frame["loaderId"], frame.get("securityOrigin", "")

            before = await committed()
            # measure inside an isolated world before copying a huge page out of the browser
            world = await cdp.send("Page.createIsolatedWorld", {"frameId": (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]})
            size = await cdp.send("Runtime.evaluate", {"expression": "document.documentElement.outerHTML.length",
                                                        "contextId": world["executionContextId"], "returnByValue": True})
            if size["result"].get("value", MAX_BYTES + 1) > MAX_BYTES:
                raise FetchError("Rendered page is larger than 8 MB")
            content = await page.content()  # read in Playwright's isolated world
            after = await committed()
            if before != after or not documents or _origin(after[1]) != _origin(documents[-1]):
                raise FetchError("The page kept navigating; its source could not be confirmed")
            return documents[-1], content
        finally:
            await asyncio.wait_for(browser.close(), 10)  # leaving async_playwright kills it regardless


PARSE_SECONDS = 30
_pool = None


def _pdf_page(url: str, body: bytes) -> dict:
    from pypdf import PdfReader

    parts, total = [], 0
    for pg in PdfReader(io.BytesIO(body)).pages[:60]:
        parts.append(pg.extract_text() or "")
        total += len(parts[-1])
        if total >= 200_000:
            break
    text = "\n".join(parts)[:200_000]
    return {"title": url.rsplit("/", 1)[-1], "description": "", "published": "", "text": text, "full_text": text,
            "links": [], "contacts": [], "jsonld": [], "tables": []}


async def _parse(fn, *args):
    """Parse untrusted bytes in a worker process that is killed if it takes too long."""
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=2, max_tasks_per_child=50)
    pool = _pool
    try:
        return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(pool, fn, *args), PARSE_SECONDS)
    except (TimeoutError, BrokenProcessPool) as e:
        if _pool is pool:
            _pool = None
            for proc in list((pool._processes or {}).values()):
                proc.kill()
            pool.shutdown(wait=False, cancel_futures=True)
        raise FetchError("Page took too long or too much memory to read") from e


async def fetch(url: str, render=False, use_cache=True) -> dict:
    await security.check_url(url)
    _check_domain(url)
    host = urlsplit(url).hostname or ""
    key = ("render:" if render else "") + url
    if use_cache:
        row = db.one("SELECT * FROM cache WHERE url=? AND fetched>?", key, db.now() - CACHE_SECONDS)
        if row:
            return json.loads(row["data"])
    if not await allowed_by_robots(url):
        raise FetchError("Disallowed by robots.txt")
    await _wait_turn(host)
    try:
        if render:
            final, html = await _render(url)
            page = await _parse(parse_html, final, html)
        else:
            async with _client() as c:
                final, status, ctype, body, charset = await _download(c, url)
                if status in (429, 502, 503, 504):
                    await asyncio.sleep(3)
                    final, status, ctype, body, charset = await _download(c, url)
            if status >= 400:
                raise FetchError(f"HTTP {status}")
            if "pdf" in ctype or body[:5] == b"%PDF-":
                page = await _parse(_pdf_page, final, body)
            elif "html" in ctype or "text" in ctype or "xml" in ctype or not ctype:
                page = await _parse(parse_html, final, _decode(body, charset))
            else:
                raise FetchError(f"Unsupported content type {ctype}")
    except httpx.TimeoutException as e:
        raise FetchError("Request timed out") from e
    except httpx.HTTPError as e:
        raise FetchError(f"Network error: {type(e).__name__}") from e
    except (FetchError, security.UnsafeURL):
        raise
    except Exception as e:
        raise FetchError(f"Could not read page: {type(e).__name__}") from e
    page.update(url=final, requested=url, accessed=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
    db.insert("cache", url=key, fetched=db.now(), data=json.dumps(page))
    return page


async def fetch_many(urls, on_page=None, render=False, use_cache=True):
    """Return (pages, failures). on_page(done, total, url, error) reports progress."""
    sem = asyncio.Semaphore(max(1, int(db.settings()["concurrency"])))
    pages, failures, done = {}, [], 0

    async def one(url):
        nonlocal done
        async with sem:
            err = None
            try:
                pages[url] = await fetch(url, render=render, use_cache=use_cache)
            except (FetchError, security.UnsafeURL) as e:
                err = str(e)
                failures.append({"url": url, "error": err})
            done += 1
            if on_page:
                on_page(done, len(urls), url, err)

    await asyncio.gather(*(one(u) for u in urls))
    return [pages[u] for u in urls if u in pages], failures
