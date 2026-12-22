"""Field extraction. A value is kept only if it literally appears on the source page."""
import re
from urllib.parse import urlsplit

from . import ai, verify

EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,200}\.[A-Za-z]{2,10}\b")
PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s\-()]{0,3})?(?:\d[\s\-()]{0,2}){8,12}\d(?![\w.])")
GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
CIN = re.compile(r"\b[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}\b")
PIN = re.compile(r"\b\d{3}\s?\d{3}\b")
BAD_EMAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg)$|@(example|sentry|domain|email)\.|wixpress", re.I)


def gstin_checksum_ok(gstin: str) -> bool:
    """Format check only. It does not mean the registration exists."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, c in enumerate(gstin[:14]):
        product = chars.index(c) * (1 + i % 2)
        total += product // 36 + product % 36
    return chars[(36 - total % 36) % 36] == gstin[14]


def invalid(name: str, value: str) -> bool:
    """True when a value does not look like what its column name promises."""
    if not value:
        return False
    key, parts = name.lower(), [p.strip() for p in value.split(";")]
    if "email" in key:
        return not all(EMAIL.fullmatch(p) for p in parts)
    if "phone" in key or "mobile" in key:
        return not all(8 <= len(re.sub(r"\D", "", p)) <= 15 for p in parts)
    if "website" in key or key == "url":
        return not all(re.match(r"https?://[^\s/]+\.[^\s/]+|https?://\d", p) for p in parts)
    if "price" in key or "year" in key:
        return not any(c.isdigit() for c in value)
    if "gstin" in key:
        return not all(GSTIN.fullmatch(p) and gstin_checksum_ok(p) for p in parts)
    return False


def contacts(page: dict) -> dict:
    text = page.get("full_text") or page.get("text", "")
    links = page.get("contacts", [])
    emails = [x[7:].split("?")[0].strip() for x in links if x.startswith("mailto:")] + EMAIL.findall(text)
    phones = [x[4:].strip() for x in links if x.startswith("tel:")]
    for line in text.splitlines():
        # bare numbers are only trusted on lines that say they are phone numbers
        if re.search(r"(?i)phone|tel\b|mobile|call|contact|whatsapp|\+\d", line):
            phones += [m.strip() for m in PHONE.findall(line)]
    seen, clean_phones = set(), []
    for p in phones:
        digits = re.sub(r"\D", "", p)
        if 8 <= len(digits) <= 15 and digits[-10:] not in seen:
            seen.add(digits[-10:])
            clean_phones.append(p)
    return {"email": list(dict.fromkeys(e.lower().rstrip(".") for e in emails if EMAIL.fullmatch(e.rstrip(".")) and not BAD_EMAIL.search(e)))[:5],
            "phone": clean_phones[:5],
            "gstin": list(dict.fromkeys(g for g in GSTIN.findall(text) if gstin_checksum_ok(g)))[:3],
            "cin": list(dict.fromkeys(CIN.findall(text)))[:3]}


def address(page: dict) -> str:
    for item in page.get("jsonld", []):
        a = item.get("address") if isinstance(item, dict) else None
        if isinstance(a, list) and a:
            a = a[0]
        if isinstance(a, str):
            return a
        if isinstance(a, dict):
            return ", ".join(str(a[k]) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry")
                             if isinstance(a.get(k), str) and a[k])
    lines = (page.get("full_text") or "").splitlines()
    for i, line in enumerate(lines):
        if PIN.search(line) and re.search(r"(?i)road|street|nagar|estate|floor|plot|marg|district|gidc|park|complex", " ".join(lines[max(0, i - 2):i + 1])):
            return ", ".join(x.strip(" ,") for x in lines[max(0, i - 2):i + 1] if len(x) < 150)[:300]
    return ""


def heuristic_field(name: str, page: dict, found: dict) -> str:
    key = name.lower().replace("_", " ")
    for kind in ("email", "phone", "gstin", "cin"):
        if kind in key:
            return "; ".join(found[kind])
    if "address" in key:
        return address(page)
    if "website" in key or key == "url":
        return f"{urlsplit(page['url']).scheme}://{urlsplit(page['url']).netloc}"
    if "title" in key or "name" in key:
        for item in page.get("jsonld", []):
            if isinstance(item, dict) and str(item.get("@type")) in ("Organization", "Corporation", "LocalBusiness", "Product") and item.get("name"):
                return str(item["name"])
        if page.get("site_name"):
            return page["site_name"]
        return re.split(r"\s[|\-–—:]\s", page.get("title", ""))[0]
    if "description" in key or "summary" in key:
        return page.get("description", "")
    m = re.search(rf"(?im)^[ \t]*{re.escape(key)}[ \t]*[:\-–][ \t]*(\S.{{1,199}})$", page.get("full_text", ""))
    return m.group(1).strip() if m else ""


async def extract_fields(page: dict, fields: list[str], log=lambda *_: None) -> dict:
    """Return {field: value}; '' means not found."""
    found = contacts(page)
    row = {f: heuristic_field(f, page, found) for f in fields}
    missing = [f for f in fields if not row[f]]
    if missing and ai.enabled():
        haystack = f"{page.get('title', '')}\n{page.get('full_text') or page.get('text', '')}"
        try:
            data = await ai.complete_json(
                "Extract the requested fields. Copy each value exactly as written in the source; use an empty string if absent. "
                "Return one JSON object keyed by field name.", f"Fields: {missing}\n{ai.wrap(1, haystack[:14000])}")
            for f in missing:
                value = data.get(f) if isinstance(data, dict) else None
                value = "; ".join(map(str, value)) if isinstance(value, list) else str(value or "")
                # anti-fabrication: every part must be on the page
                parts = [p.strip() for p in re.split(r"[;,]", value) if p.strip()]
                if parts and all(verify._norm(p) in verify._norm(haystack) for p in parts):
                    row[f] = value
        except ai.AIError as e:
            log("warn", f"AI extraction failed: {e}")
    return row
