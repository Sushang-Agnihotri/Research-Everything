"""Evidence checking and confidence labels. No invented percentages."""
import re
from urllib.parse import urlsplit

AUTHORITATIVE = re.compile(r"(\.gov(\.[a-z]{2})?|\.nic\.in|\.edu(\.[a-z]{2})?|\.ac\.[a-z]{2}|\.int)$")
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu", "nic", "res"}


def domain(url: str) -> str:
    """Registrable domain, approximated (good enough to count independent sources)."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    parts = host.split(".")
    n = 3 if len(parts) > 2 and parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def authoritative(url: str) -> bool:
    return bool(AUTHORITATIVE.search(urlsplit(url).hostname or ""))


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower()).strip()


def quote_in(quote: str, text: str) -> bool:
    n = _norm(quote)
    return len(n) >= 15 and n in _norm(text)


def confidence(urls: list[str], conflicting=False) -> str:
    if conflicting:
        return "Conflicting information"
    if not urls:
        return "Unverified"
    if any(authoritative(u) for u in urls):
        return "Verified by authoritative source"
    if len({domain(u) for u in urls}) > 1:
        return "Supported by multiple sources"
    return "Supported by one source"


STOP = set("the a an of in on for and or to is are was were with by from at as be this that it its what which who how "
           "find research list top best compare about me using across sources least".split())


def terms(query: str) -> list[str]:
    return [w for w in _norm(query).split() if w not in STOP and len(w) > 2 and not w.isdigit()]


def sentences(text: str):
    for s in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = s.strip()
        if 60 <= len(s) <= 400:
            yield s


# sales talk and page furniture say little about the topic
PROMO = re.compile(r"(?i)^(we\b|we['’]|our\b|click\b|subscribe\b|sign up\b|read more\b|in this (article|guide|post)\b)|cookie|all rights reserved")
MARKERS = re.compile(r"\s*\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\]")  # the source page's own footnote numbers


def extractive_findings(query: str, pages: list[dict], limit=15) -> list[dict]:
    """No-AI mode: the most relevant real sentences, grouped when different sites say nearly the same."""
    from rapidfuzz import fuzz

    words = terms(query)
    scored = []
    for p in pages:
        best = []
        for s in sentences(p["text"]):
            low = s.lower()
            score = sum(w in low for w in words) / max(1, len(words))
            if score > 0 and s[0].isupper() and s[-1] in ".!" and not PROMO.search(s):
                best.append((score + (0.1 if any(c.isdigit() for c in s) else 0), s))
        scored += [(sc, s, p["url"]) for sc, s in sorted(best, reverse=True)[:4]]
    groups: list[dict] = []
    for _, s, url in sorted(scored, reverse=True):
        match = next((g for g in groups if fuzz.token_set_ratio(g["text"], s) >= 82), None)
        if match:
            if url not in match["sources"]:
                match["sources"].append(url)
                match["evidence"].append({"url": url, "quote": s})
        else:
            groups.append({"text": s, "sources": [url], "evidence": [{"url": url, "quote": s}]})
    # at most 3 findings per page so one site cannot dominate
    used: dict = {}
    out = []
    for g in groups:
        u = g["sources"][0]
        if used.get(u, 0) < 3:
            used[u] = used.get(u, 0) + 1
            out.append({**g, "text": MARKERS.sub("", g["text"]), "confidence": confidence(g["sources"])})  # evidence stays verbatim
        if len(out) >= limit:
            break
    return out
