"""Job handlers. Each takes (params, ctx) and returns the common result shape."""
import datetime as dt
import hashlib
import re
from urllib.parse import urlsplit

from rapidfuzz import fuzz

from . import ai, db, documents, extract, fetch, search, verify

DIRECTORY_SITES = re.compile(r"(wikipedia|facebook|linkedin|twitter|x\.com|instagram|youtube|indiamart|tradeindia|justdial|reddit|quora|"
                             r"glassdoor|ambitionbox|agroinfomart|dial4trade|zaubacorp|tofler|crunchbase|dnb\.com|yellowpages|exportersindia|amazon|flipkart|google)\.", re.I)


def result(summary="", findings=None, tables=None, sources=None, limitations=None, method=None, **extra):
    return {"summary": summary, "findings": findings or [], "tables": tables or [], "sources": sources or [],
            "limitations": limitations or [], "method": method or [], "date": dt.date.today().isoformat(), **extra}


def source_of(page):
    return {"url": page["url"], "title": page.get("title") or page["url"], "accessed": page.get("accessed", ""),
            "authoritative": verify.authoritative(page["url"])}


def table(name, columns, rows):
    return {"name": name, "columns": columns, "rows": rows}


async def _search(ctx, queries, limit, opts=None, providers=None):
    ctx.stage("Searching", 10)
    hits = await search.search(queries, limit=limit, opts=opts, providers=providers, log=ctx.log)
    ctx.log("info", f"{len(hits)} unique search results")
    return hits


async def _read(ctx, urls, lo=25, hi=70, render=False, use_cache=True):
    ctx.stage(f"Reading {len(urls)} pages", lo)

    def on_page(done, total, url, err):
        ctx.progress(lo + (hi - lo) * done // max(1, total))
        ctx.log("warn" if err else "info", f"{'Skipped' if err else 'Read'} {url}" + (f" ({err})" if err else ""))

    return await fetch.fetch_many(urls, on_page=on_page, render=render, use_cache=use_cache)


def _limit(params, default):
    return max(1, min(int(params.get("limit") or default), int(db.settings()["max_pages"]) * 5))


def _opts(params):
    return {k: params.get(k) for k in ("timelimit", "region", "language", "site", "vertical") if params.get(k)}


def _failures(failures):
    return [f"Could not read {len(failures)} page(s): " + "; ".join(f"{f['url']} ({f['error']})" for f in failures[:5])] if failures else []


# ---------- general research ----------

async def plan_queries(objective, ctx):
    if ai.enabled():
        try:
            plan = await ai.complete_json(
                'Plan web research. Return {"queries": [3-6 short search queries], "criteria": [inclusion criteria], "needed": [information needed]}.',
                f"Objective: {objective}", task="plan")
            if plan.get("queries"):
                return {"queries": [str(q) for q in plan["queries"][:6]], "criteria": plan.get("criteria", []), "needed": plan.get("needed", [])}
        except (ai.AIError, AttributeError) as e:
            ctx.log("warn", f"AI planning failed, using keyword plan: {e}")
    core = " ".join(verify.terms(objective)) or objective
    return {"queries": list(dict.fromkeys([objective, core, f"{core} report"])), "criteria": [f"Mentions: {core}"], "needed": []}


async def ai_findings(objective, pages, ctx):
    sources = "\n".join(ai.wrap(i, p["text"][:int(ai.source_budget() / max(1, len(pages)))]) for i, p in enumerate(pages, 1))
    data = await ai.complete_json(
        'Answer the objective from the sources. Return {"summary": "short answer citing [n]", "findings": [{"text": "one claim", '
        '"conflict": false, "evidence": [{"source": n, "quote": "exact sentence copied from that source"}]}]}. '
        "Set conflict true when sources disagree and describe the disagreement in text.",
        f"Objective: {objective}\n{sources}", task="write")
    findings = []
    for f in (data.get("findings") or [])[:30]:
        good = []
        for e in f.get("evidence") or []:
            try:
                page = pages[int(e["source"]) - 1]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            if int(e["source"]) > 0 and verify.quote_in(str(e.get("quote", "")), page["text"]):
                good.append({"url": page["url"], "quote": e["quote"]})
        urls = list(dict.fromkeys(g["url"] for g in good))
        findings.append({"text": str(f.get("text", "")), "sources": urls, "evidence": good,
                         "confidence": verify.confidence(urls, bool(f.get("conflict")) and bool(urls))})
    return str(data.get("summary", "")), findings


async def research(params, ctx):
    objective = params["query"].strip()
    ctx.stage("Planning", 3)
    plan = await plan_queries(objective, ctx)
    ctx.plan(plan)
    want = _limit(params, 12)
    hits = await _search(ctx, plan["queries"], max(8, want), _opts(params))
    pages, failures = await _read(ctx, [h["url"] for h in hits[:want]])
    if not pages:
        return result("Not found: no readable sources.", limitations=["No pages could be read."] + _failures(failures))
    ctx.stage("Verifying and writing", 80)
    limitations = _failures(failures)
    summary, findings = "", []
    if ai.enabled():
        try:
            summary, findings = await ai_findings(objective, pages, ctx)
            limitations.append("The summary is AI-written interpretation; check the quoted evidence. 'Unverified' means the quote was not found in the source.")
        except (ai.AIError, AttributeError) as e:
            ctx.log("warn", f"AI synthesis failed: {e}")
            limitations.append(f"AI synthesis failed ({e}); showing extracted sentences instead.")
    if not findings:
        findings = verify.extractive_findings(objective, pages)
        summary = summary or (f"Read {len(pages)} sources. Key sentences that match the objective are listed below, quoted from the sources."
                              if findings else "Not found: the sources did not contain matching statements.")
        if not ai.enabled():
            limitations.append("No AI model configured: findings are quoted sentences, not interpreted or cross-checked for contradictions.")
    tbl = table("Sources", ["title", "url", "accessed"], [{**source_of(p), "_source": p["url"]} for p in pages])
    return result(summary, findings, [tbl], [source_of(p) for p in pages], limitations,
                  [f"Search queries: {'; '.join(plan['queries'])}", f"Providers: {', '.join(db.settings()['search_providers'])}",
                   f"{len(pages)} pages read, {len(failures)} skipped."])


# ---------- companies ----------

COMPANY_COLUMNS = ["name", "website", "description", "email", "phone", "address", "gstin", "cin", "confidence"]


LISTING = re.compile(r"(?i)\bb2b\b|directory|marketplace|business portal|yellow pages|find (suppliers|manufacturers)")


def dedupe_companies(rows):
    out = []
    for row in rows:
        dup = next((o for o in out if verify.domain(o["website"]) == verify.domain(row["website"])
                    or fuzz.token_sort_ratio(o["name"].lower(), row["name"].lower()) >= 92), None)
        if not dup:
            out.append(row)
            continue
        for k, v in row.items():
            if not dup.get(k):
                dup[k] = v
        dup["_duplicates"] = dup.get("_duplicates", 0) + 1
    return out


def company_name(name, title, base):
    """Page titles are often SEO text; prefer the part that resembles the domain."""
    label = verify.domain(base).split(".")[0]
    parts = [p.strip() for p in [name, *re.split(r"[|,:–—]| - ", title)] if 2 < len(p.strip()) < 70]
    best = max(parts, key=lambda p: fuzz.partial_ratio(re.sub(r"\W", "", p.lower()), label), default="")
    if best and fuzz.partial_ratio(re.sub(r"\W", "", best.lower()), label) >= 70:
        return best
    generic = re.search(r"(?i)manufactur|supplier|export|^home$|welcome|best|latest|buy ", name)
    return label.replace("-", " ").title() if generic or len(name) <= 2 else name


async def company_profile(home, ctx, extra_fields=()):
    base = f"{urlsplit(home['url']).scheme}://{urlsplit(home['url']).netloc}"
    host = lambda u: (urlsplit(u).netloc.lower().removeprefix("www."))
    subpages = [u for u in home["links"] if host(u) == host(base) and re.search(r"(?i)contact|about|product|reach", urlsplit(u).path)]
    others, _ = await fetch.fetch_many(subpages[:3])
    pages = [home] + [p for p in others if host(p["url"]) == host(base)]
    merged = {**home, "full_text": "\n".join(p["full_text"] for p in pages), "contacts": [c for p in pages for c in p["contacts"]],
              "jsonld": [j for p in pages for j in p["jsonld"]], "url": base}
    fields = ["name", "website", "description", "email", "phone", "address", "gstin", "cin", *extra_fields]
    row = await extract.extract_fields(merged, fields, ctx.log)
    row["name"] = company_name(row["name"], home["title"], base)
    row["confidence"] = "Verified by authoritative source" if verify.authoritative(base) else "Supported by one source"
    row["_source"] = base
    row["_pages"] = [p["url"] for p in pages]
    return row


async def company(params, ctx):
    query = params["query"].strip()
    location = (params.get("location") or "").strip()
    want = _limit(params, 10)
    ctx.stage("Planning", 3)
    full = f"{query} {location}".strip()
    queries = list(dict.fromkeys([full, f"{full} company official website", f"{full} manufacturers contact", f"list of {full} companies"]))
    plan = {"queries": queries, "criteria": [f"Own website (not a directory or social page) matching: {full}"], "needed": COMPANY_COLUMNS[:-1]}
    urls = [u.strip() for u in params.get("urls", []) if u.strip()]
    if not urls:
        ctx.plan(plan)
        hits = await _search(ctx, queries, min(50, want * 2), _opts(params))
        seen = set()
        for h in hits:
            d = verify.domain(h["url"])
            if d not in seen and not DIRECTORY_SITES.search(urlsplit(h["url"]).netloc) and \
                    not re.search(r"(?i)top[-_ ]?\d+|list-of|/blog", h["url"] + h["title"]):
                seen.add(d)
                urls.append(f"{urlsplit(h['url']).scheme}://{urlsplit(h['url']).netloc}/")
    urls = urls[:int(want * 2) + 2]
    homes, failures = await _read(ctx, urls, 25, 55)
    words = verify.terms(query)
    rows = []
    for i, home in enumerate(homes):
        ctx.stage(f"Profiling {home['url']}", 55 + 35 * i // max(1, len(homes)))
        if not params.get("urls") and words and not any(w in home["full_text"].lower() for w in words):
            ctx.log("info", f"Excluded (does not mention the topic): {home['url']}")
            continue
        if not params.get("urls") and LISTING.search(f"{home['title']} {home['description']}"):
            ctx.log("info", f"Excluded (directory or marketplace): {home['url']}")
            continue
        row = await company_profile(home, ctx)
        if location and location.lower() not in " ".join(row.get("address", "").split() + [home["full_text"].lower()]).lower():
            row["_note"] = "Location not confirmed on the website"
        rows.append(row)
    rows = dedupe_companies(rows)[:want]
    missing = {c: sum(not r.get(c) for r in rows) for c in COMPANY_COLUMNS if c != "confidence"}
    limitations = _failures(failures) + [f"Missing '{c}' for {n} of {len(rows)} companies." for c, n in missing.items() if n]
    limitations += ["Details are as published on each company website and are not registry-verified. GSTIN values pass a checksum only; "
                    "confirm registrations on the GST and MCA portals."]
    if len(rows) < want:
        limitations.append(f"Found {len(rows)} of {want} requested companies.")
    if any(r.get("_note") for r in rows):
        limitations.append(f"'{location}' was not confirmed for: " + ", ".join(r["name"] for r in rows if r.get("_note")))
    return result(f"{len(rows)} companies found for '{full}'.", tables=[table("Companies", COMPANY_COLUMNS, rows)],
                  sources=[source_of(h) for h in homes if any(verify.domain(h["url"]) == verify.domain(r["website"]) for r in rows)],
                  limitations=limitations, method=[f"Queries: {'; '.join(queries)}", "Directory and social sites excluded.",
                                                   "Home, contact and about pages read; duplicates merged by domain and name."])


# ---------- extraction / crawl ----------

async def extract_job(params, ctx):
    urls = list(dict.fromkeys(u.strip() for u in params.get("urls", []) if u.strip()))[:500]
    fields = [f.strip() for f in params.get("fields", []) if f.strip()] or ["title", "email", "phone"]
    if not urls:
        raise ValueError("Add at least one URL")
    pages, failures = await _read(ctx, urls, 5, 55, render=bool(params.get("render")))
    rows = []
    for i, page in enumerate(pages):
        ctx.stage("Extracting fields", 55 + 40 * i // max(1, len(pages)))
        row = await extract.extract_fields(page, fields, ctx.log)
        row.update(url=page["url"], _source=page["url"], _missing=[f for f in fields if not row[f]],
                   _invalid=[f for f in fields if extract.invalid(f, row[f])])
        rows.append(row)
    seen = {}
    for r in rows:
        key = tuple(str(r[f]).lower() for f in fields)
        if any(key) and key in seen:
            r["_duplicate_of"] = seen[key]
        seen.setdefault(key, r["url"])
    for f in failures:
        rows.append({**{k: "" for k in fields}, "url": f["url"], "_source": f["url"], "_error": f["error"], "_missing": fields})
    total = len(rows) * len(fields)
    filled = sum(bool(r[f]) for r in rows for f in fields)
    lim = _failures(failures) + [f"{total - filled} of {total} values not found; empty cells were not guessed."]
    if not ai.enabled():
        lim.append("No AI model configured: only contact fields, titles, descriptions, addresses and 'Label: value' lines can be extracted.")
    return result(f"Extracted {len(fields)} fields from {len(pages)} of {len(urls)} URLs.", tables=[table("Extracted data", ["url", *fields], rows)],
                  sources=[source_of(p) for p in pages], limitations=lim, method=["Each value was taken from the page text or page metadata."])


async def crawl(params, ctx):
    start = params["url"].strip()
    s = db.settings()
    max_pages = max(1, min(int(params.get("limit") or s["max_pages"]), 500))
    depth_limit = max(0, min(int(params.get("depth") if params.get("depth") not in (None, "") else s["max_depth"]), 5))
    root = urlsplit(start)
    host = root.netloc.removeprefix("www.")
    queue, seen, pages, failures = [(start, 0)], {search.norm_url(start)}, [], []
    if params.get("sitemap", True):
        try:
            sm = await fetch.fetch(f"{root.scheme}://{root.netloc}/sitemap.xml")
            found = re.findall(r"https?://[^\s<]+", sm["full_text"])
            for u in found[:max_pages * 2]:
                if urlsplit(u).netloc.removeprefix("www.") == host and not u.endswith(".xml") and search.norm_url(u) not in seen:
                    seen.add(search.norm_url(u))
                    queue.append((u, 1))
            ctx.log("info", f"Sitemap: {len(found)} entries")
        except Exception as e:
            ctx.log("info", f"No usable sitemap: {e}")
    while queue and len(pages) < max_pages:
        batch, queue = queue[:min(8, max_pages - len(pages))], queue[min(8, max_pages - len(pages)):]
        got, failed = await fetch.fetch_many([u for u, _ in batch], render=bool(params.get("render")))
        failures += failed
        depth_of = dict(batch)
        for p in got:
            d = depth_of.get(p["requested"], 0)
            pages.append(p)
            if d < depth_limit:
                for link in p["links"]:
                    key = search.norm_url(link)
                    if urlsplit(link).netloc.removeprefix("www.") == host and key not in seen and len(seen) < 3000 \
                            and not re.search(r"(?i)\.(jpe?g|png|gif|svg|zip|mp4|css|js|webp)($|\?)", link):
                        seen.add(key)
                        queue.append((link, d + 1))
        ctx.stage(f"Crawled {len(pages)} pages", min(95, 100 * len(pages) // max_pages))
    rows = [{"url": p["url"], "title": p["title"], "description": p["description"], "words": len(p["text"].split()),
             **{k: "; ".join(v) for k, v in extract.contacts(p).items()}, "_source": p["url"]} for p in pages]
    tables = [table("Pages", ["url", "title", "description", "words", "email", "phone"], rows)]
    for p in pages:
        for t in p["tables"]:
            if len(tables) < 11:
                head = [c or f"col{i + 1}" for i, c in enumerate(t[0])]
                head = [h if head.index(h) == i else f"{h} ({i + 1})" for i, h in enumerate(head)]
                tables.append(table(f"Table {len(tables)}: {p['title'][:40]}", head,
                                    [{**dict(zip(head, r)), "_source": p["url"]} for r in t[1:]]))
    return result(f"Crawled {len(pages)} pages from {host}.", tables=tables, sources=[source_of(p) for p in pages],
                  limitations=_failures(failures), method=[f"Max {max_pages} pages, depth {depth_limit}, robots.txt respected."],
                  pages=[{"url": p["url"], "text": p["text"][:4000]} for p in pages])


# ---------- products / academic / github ----------

PRICE = re.compile(r"(?:₹|Rs\.?\s?|INR\s?|US\$|\$|€|£)\s?\d[\d,]*(?:\.\d{1,2})?")


def offers(page):
    out = []

    def walk(node, name=""):
        if isinstance(node, list):
            for n in node:
                walk(n, name)
        elif isinstance(node, dict):
            name = node.get("name") if "Product" in str(node.get("@type")) else name
            price = node.get("price") or node.get("lowPrice")
            if price and name:
                out.append({"product": str(name), "price": f"{node.get('priceCurrency', '')} {price}".strip(), "basis": "Listed in page product data"})
            for key in ("offers", "@graph", "itemListElement", "item"):
                if key in node:
                    walk(node[key], name)

    walk(page.get("jsonld", []))
    if not out and page.get("price_meta"):
        out.append({"product": page.get("title", ""), "price": page["price_meta"], "basis": "Listed in page price tags"})
    if not out:
        m = PRICE.search(page.get("text", ""))
        if m:
            out.append({"product": page.get("title", ""), "price": m.group(0), "basis": "Price mentioned in text (may not be this product)"})
    return out[:5]


async def product(params, ctx):
    q = params["query"].strip()
    want = _limit(params, 10)
    hits = await _search(ctx, [q, f"{q} price", f"{q} specifications comparison"], want, _opts(params))
    pages, failures = await _read(ctx, [h["url"] for h in hits[:want]])
    today = dt.date.today().isoformat()
    rows = [{**o, "seller": verify.domain(p["url"]), "observed": today, "_source": p["url"], "url": p["url"]} for p in pages for o in offers(p)]
    findings = verify.extractive_findings(q, pages, 10)
    summary = f"{len(rows)} price observations from {len(pages)} pages."
    if ai.enabled() and pages:
        try:
            summary, findings = await ai_findings(f"Compare products, features and suppliers: {q}", pages, ctx)
        except (ai.AIError, AttributeError) as e:
            ctx.log("warn", f"AI comparison failed: {e}")
    return result(summary, findings, [table("Prices", ["product", "price", "seller", "observed", "basis", "url"], rows)],
                  [source_of(p) for p in pages], _failures(failures) + ["Prices are observations on the date shown and may change; taxes and shipping may differ.",
                                                                        "No market size or demand figures are estimated."],
                  [f"Searched prices and specifications for: {q}"])


def cite(h):
    authors = ", ".join(h.get("authors") or []) or "Unknown author"
    doi = f" https://doi.org/{h['doi']}" if h.get("doi") else f" {h['url']}"
    return f"{authors} ({h.get('date') or 'n.d.'}). {h['title']}. {h.get('venue') or ''}.{doi}".replace("..", ".")


async def academic(params, ctx):
    q = params["query"].strip()
    providers = [p for p in params.get("providers", []) if p in search.SCHOLARLY] or ["openalex", "crossref", "arxiv"]
    hits = await _search(ctx, [q], _limit(params, 15), providers=providers)
    by_title: dict = {}
    for h in hits:
        key = re.sub(r"\W", "", h["title"].lower())
        if key and key not in by_title:
            by_title[key] = h
    papers = list(by_title.values())
    rows = [{"title": h["title"], "authors": ", ".join(h.get("authors") or []), "year": h["date"], "venue": h.get("venue", ""),
             "citations": h.get("citations") if h.get("citations") is not None else "", "database": h["provider"],
             "url": h["url"], "abstract": h["snippet"], "_source": h["url"]} for h in papers]
    summary = f"{len(papers)} publications found in {', '.join(providers)}."
    lim = ["Only titles, metadata and abstracts were read, not full texts.", "Verify each citation before using it."]
    if ai.enabled() and papers:
        ctx.stage("Summarizing abstracts", 75)
        body = "\n".join(ai.wrap(i, f"{h['title']}\n{h['snippet']}") for i, h in enumerate(papers[:20], 1))
        try:
            data = await ai.complete_json('Return {"summary": "what the authors report, with [n] references; then methodology differences and '
                                          'research gaps labelled as AI interpretation"}.', f"Topic: {q}\n{body}", task="write")
            summary = str(data.get("summary", summary))
            lim.append("Gaps and comparisons in the summary are AI interpretation of abstracts.")
        except (ai.AIError, AttributeError) as e:
            ctx.log("warn", f"AI summary failed: {e}")
    return result(summary, tables=[table("Publications", ["title", "authors", "year", "venue", "citations", "database", "url", "abstract"], rows)],
                  sources=[{"url": h["url"], "title": h["title"], "accessed": dt.date.today().isoformat(), "authoritative": False} for h in papers],
                  limitations=lim, method=[f"Databases: {', '.join(providers)}. De-duplicated by title."], bibliography=[cite(h) for h in papers])


async def github(params, ctx):
    q = params["query"].strip()
    hits = await _search(ctx, [q], _limit(params, 15), providers=["github"])
    columns = ["title", "stars", "license", "language", "date", "archived", "open_issues", "snippet", "url"]
    rows = [{**{c: h.get(c, "") for c in columns}, "_source": h["url"]} for h in hits]
    return result(f"{len(rows)} repositories for '{q}'.", tables=[table("Repositories", columns, rows)],
                  sources=[{"url": h["url"], "title": h["title"], "accessed": dt.date.today().isoformat(), "authoritative": False} for h in hits],
                  limitations=["Stars show popularity, not quality or security. Check each license yourself."], method=["GitHub repository search API."])


# ---------- documents ----------

async def docqa(params, ctx):
    ids = params.get("doc_ids") or [d["id"] for d in db.q("SELECT id FROM documents WHERE status='ready'")]
    docs = [d for d in (db.one("SELECT * FROM documents WHERE id=?", i) for i in ids) if d]
    if not docs:
        raise ValueError("Upload and select at least one document")
    mode = params.get("mode", "ask")
    q = (params.get("query") or "").strip()
    sources = [{"url": f"document:{d['id']}", "title": d["name"], "accessed": dt.date.today().isoformat(), "authoritative": False} for d in docs]
    ctx.stage("Reading documents", 30)
    findings, tables, lim = [], [], []
    if mode == "compare":
        from collections import Counter

        texts = {d["name"] + f" [{d['id'][:4]}]": documents.full_text(d["id"]) for d in docs}
        sets = {n: Counter(verify.terms(t)) for n, t in texts.items()}
        common = set.intersection(*(set(c) for c in sets.values())) if len(sets) > 1 else set()
        rows = [{"document": n, "words": len(texts[n].split()), "distinctive terms": ", ".join(w for w, _ in c.most_common() if w not in common)[:300],
                 "emails/phones": "; ".join(sum((extract.contacts({"text": texts[n]})[k] for k in ("email", "phone")), []))} for n, c in sets.items()]
        tables.append(table("Comparison", ["document", "words", "distinctive terms", "emails/phones"], rows))
        summary = f"Compared {len(docs)} documents. Shared terms: {', '.join(sorted(common)[:30]) or 'none'}."
        chunks = [{"name": d["name"], "ref": "start", "text": documents.full_text(d["id"])[:int(ai.source_budget() / len(docs))]} for d in docs]
        question = q or "Compare these documents: similarities, differences and conflicting figures."
    else:
        question = q or ("Summarize these documents" if mode == "summarize" else "")
        if not question:
            raise ValueError("Type a question")
        chunks = documents.retrieve(question, ids)
        if mode == "summarize" or not chunks and ai.enabled():
            chunks = [{"name": d["name"], "ref": "start", "text": documents.full_text(d["id"])[:int(ai.source_budget() / len(docs))]} for d in docs]
        summary = f"{len(chunks)} relevant passages found." if chunks else "Not found in the selected documents."
    if ai.enabled() and chunks:
        ctx.stage("Writing answer", 70)
        body = "\n".join(ai.wrap(i, f"({c['name']}, {c['ref']})\n{c['text']}") for i, c in enumerate(chunks, 1))
        try:
            data = await ai.complete_json('Return {"answer": "...with [n] references", "findings": [{"text": "...", "source": n, "quote": "exact words"}]}.'
                                          " Say Not found if the sources do not answer.", f"Question: {question}\n{body}", task="write")
            summary = str(data.get("answer", summary))
            for f in data.get("findings", [])[:20]:
                try:
                    c = chunks[int(f["source"]) - 1]
                except (KeyError, ValueError, IndexError, TypeError):
                    continue
                ok = verify.quote_in(str(f.get("quote", "")), c["text"])
                findings.append({"text": str(f.get("text", "")), "sources": [f"{c['name']}, {c['ref']}"],
                                 "evidence": [{"url": f"{c['name']}, {c['ref']}", "quote": str(f.get("quote", ""))}] if ok else [],
                                 "confidence": "Supported by one source" if ok else "Unverified"})
        except (ai.AIError, AttributeError) as e:
            ctx.log("warn", f"AI answer failed: {e}")
            lim.append(f"AI answer failed: {e}")
    if not findings and mode != "compare":
        words = verify.terms(question)
        for c in chunks[:10]:
            best = max(verify.sentences(c["text"]), key=lambda s: sum(w in s.lower() for w in words), default=c["text"][:300])
            ref = f"{c['name']}, {c['ref']}"
            findings.append({"text": best, "sources": [ref], "evidence": [{"url": ref, "quote": best}], "confidence": "Supported by one source"})
    if not ai.enabled():
        lim.append("No AI model configured: results are matching passages, not a written answer.")
    return result(summary, findings, tables, sources, lim, [f"Full-text retrieval over {len(docs)} document(s)."])


# ---------- monitoring ----------

async def monitor(params, ctx):
    url = params["url"].strip()
    ctx.stage("Checking page", 30)
    page = await fetch.fetch(url, use_cache=False, render=bool(params.get("render")))
    watch = (params.get("watch") or "").strip().lower()
    if watch == "price":
        content = " ".join(o["price"] for o in offers(page)) or "no price found"
    else:
        content = page["text"]
    digest = hashlib.sha256(content.encode()).hexdigest()
    previous = db.one("SELECT result FROM jobs WHERE kind='monitor' AND status='done' AND title=? ORDER BY created DESC LIMIT 1", ctx.title)
    import json

    old = json.loads(previous["result"]) if previous else {}
    if old.get("url") != url:
        old = {}
    changed = bool(old) and old.get("digest") != digest
    lines = content.splitlines()
    added = [x for x in lines if x not in set(old.get("content", "").splitlines())][:30] if changed else []
    summary = ("CHANGED since the last check." if changed else "No change since the last check." if old else "First check: baseline saved.")
    return result(f"{summary} {url}", tables=[table("New lines", ["line"], [{"line": x, "_source": url} for x in added])],
                  sources=[source_of(page)], url=url, digest=digest, content=content[:50000], changed=changed)


HANDLERS = {"research": research, "company": company, "extract": extract_job, "crawl": crawl, "product": product,
            "academic": academic, "github": github, "documents": docqa, "monitor": monitor}
