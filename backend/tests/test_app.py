"""Real tests: a local HTTP site, real files, the real API. No network needed."""
import asyncio
import io
import json
import os
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["RE_DATA_DIR"] = tempfile.mkdtemp()

import pytest
from fastapi.testclient import TestClient

from re_app import ai, db, documents, extract, reports, research, scheduler, search, security, verify
from re_app.main import app

H = {"x-re": "1"}


def company_html(name, email):
    return (f"<html><head><title>{name} | Home</title><meta name='description' content='{name} makes solar panels.'></head><body>"
            f"<h1>{name}</h1><p>{name} is a manufacturer of solar panel and inverter systems for homes and offices.</p>"
            f"<p>Email: <a href='mailto:{email}'>{email}</a></p><p>Phone: +91 98790 43210</p><p>GSTIN: 27AAPFU0939F1ZV</p>"
            "<table><tr><th>Product</th><th>Grade</th></tr><tr><td>Inverter</td><td>98%</td></tr></table></body></html>")


@pytest.fixture(scope="module")
def site():
    root = Path(tempfile.mkdtemp())
    (root / "a.html").write_text(company_html("Alpha Solar", "info@alpha-solar.test"))
    (root / "b.html").write_text(company_html("Beta Power", "sales@beta-power.test"))
    (root / "robots.txt").write_text("User-agent: *\nDisallow: /private.html\n")
    (root / "private.html").write_text("<p>secret</p>")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["RE_ALLOW_PRIVATE"] = "1"
    yield f"http://127.0.0.1:{server.server_port}", root
    server.shutdown()
    os.environ.pop("RE_ALLOW_PRIVATE", None)


@pytest.fixture(scope="module")
def client():
    with TestClient(app, base_url="http://127.0.0.1:8790") as c:
        c.put("/api/settings", json={"settings": {"crawl_delay": 0}}, headers=H)
        yield c


def wait(client, job_id):
    for _ in range(200):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def run_job(client, kind, params):
    r = client.post("/api/jobs", json={"kind": kind, "params": params}, headers=H)
    assert r.status_code == 200, r.text
    return wait(client, r.json()["id"])


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://10.0.0.1", "http://169.254.169.254/latest", "http://[::1]/",
                                 "http://[::ffff:127.0.0.1]/", "http://localhost:8790", "file:///etc/passwd", "http://u:p@example.com",
                                 "ftp://example.com", "http://2130706433/"])
def test_ssrf_blocked(url, monkeypatch):
    monkeypatch.delenv("RE_ALLOW_PRIVATE", raising=False)
    with pytest.raises(security.UnsafeURL):
        asyncio.run(security.check_url(url))


def test_extract_urls_end_to_end(client, site):
    base, _ = site
    job = run_job(client, "extract", {"urls": [f"{base}/a.html", f"{base}/b.html", f"{base}/missing.html", f"{base}/private.html", "nonsense"],
                                      "fields": ["company name", "email", "phone", "turnover"]})
    assert job["status"] == "done", job
    rows = job["result"]["tables"][0]["rows"]
    assert rows[0]["email"] == "info@alpha-solar.test" and rows[0]["company name"] == "Alpha Solar"
    assert rows[0]["turnover"] == "" and "turnover" in rows[0]["_missing"]
    errors = " ".join(r.get("_error", "") for r in rows)
    assert "404" in errors and "robots" in errors and "http" in errors


def test_company_and_dedupe(client, site):
    base, _ = site
    job = run_job(client, "company", {"query": "solar panel", "urls": [f"{base}/a.html"]})
    row = job["result"]["tables"][0]["rows"][0]
    assert row["gstin"] == "27AAPFU0939F1ZV" and "info@alpha-solar.test" in row["email"]
    merged = research.dedupe_companies([{"name": "Alpha Solar Pvt Ltd", "website": "https://www.alpha.test", "email": ""},
                                        {"name": "Alpha Solar", "website": "https://alpha.test/about", "email": "x@alpha.test"},
                                        {"name": "Gamma", "website": "https://gamma.co.in", "email": ""}])
    assert len(merged) == 2 and merged[0]["email"] == "x@alpha.test"


def test_crawl_tables_and_monitor(client, site):
    base, root = site
    job = run_job(client, "crawl", {"url": f"{base}/a.html", "limit": 3, "sitemap": False})
    assert job["result"]["tables"][1]["rows"][0]["Product"] == "Inverter"
    first = run_job(client, "monitor", {"url": f"{base}/b.html"})
    assert not first["result"]["changed"]
    (root / "b.html").write_text(company_html("Beta Power Limited", "new@beta-power.test"))
    second = run_job(client, "monitor", {"url": f"{base}/b.html"})
    assert second["result"]["changed"], second["result"]["summary"]


def test_research_with_stub_search_verifies_quotes(client, site, monkeypatch):
    base, _ = site

    async def fake_search(queries, **kw):
        return [{"url": f"{base}/a.html"}, {"url": f"{base}/b.html"}]

    monkeypatch.setattr(search, "search", fake_search)
    job = run_job(client, "research", {"query": "solar panel manufacturer"})
    assert job["status"] == "done", job
    assert job["result"]["findings"] and all(f["evidence"] for f in job["result"]["findings"])

    async def fake_ai(system, prompt, task="write"):
        if task == "plan":
            return '{"queries": ["solar panel"]}'
        return json.dumps({"summary": "s [1]", "findings": [
            {"text": "real", "evidence": [{"source": 1, "quote": "manufacturer of solar panel and inverter systems"}]},
            {"text": "invented", "evidence": [{"source": 1, "quote": "revenue of 500 crore rupees last year"}]}]})

    monkeypatch.setattr(ai, "complete", fake_ai)
    monkeypatch.setattr(ai, "enabled", lambda: True)
    found = run_job(client, "research", {"query": "solar panel"})["result"]["findings"]
    assert [f["confidence"] for f in found] == ["Supported by one source", "Unverified"]


def test_failure_and_retry(client, monkeypatch):
    async def down(*a, **k):
        raise search.SearchError("All search providers failed. offline")

    monkeypatch.setattr(search, "search", down)
    job = run_job(client, "research", {"query": "anything"})
    assert job["status"] == "failed" and "offline" in job["error"]

    async def empty(*a, **k):
        return []

    monkeypatch.setattr(search, "search", empty)
    client.post(f"/api/jobs/{job['id']}/retry", headers=H)
    assert wait(client, job["id"])["status"] == "done"


def make_docs():
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    from reportlab.pdfgen import canvas

    files = []
    for i, price in enumerate((450, 520), 1):
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        c.drawString(72, 750, f"Quotation {i}: copper wire price is {price} rupees per kilogram.")
        c.save()
        files.append((f"quote{i}.pdf", buf.getvalue()))
    d, buf = Document(), io.BytesIO()
    d.add_paragraph("Cable specification.")
    d.save(buf)
    files.append(("spec.docx", buf.getvalue()))
    wb, buf = Workbook(), io.BytesIO()
    wb.active.append(["item", "qty"])
    wb.active.append(["cable", 20])
    wb.save(buf)
    files.append(("stock.xlsx", buf.getvalue()))
    p, buf = Presentation(), io.BytesIO()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "Market plan"
    p.save(buf)
    files.append(("plan.pptx", buf.getvalue()))
    return files + [("list.csv", b"name,city\nAlpha,Springfield\n"), ("corrupt.pdf", b"%PDF-1.4 garbage"), ("virus.exe", b"MZ")]


def test_documents(client):
    out = client.post("/api/documents", files=[("files", f) for f in make_docs()], headers=H).json()
    status = {d["name"]: d["status"] for d in out}
    assert status.pop("corrupt.pdf") == "failed" and status.pop("virus.exe") == "failed"
    assert set(status.values()) == {"ready"}, out
    ids = [d["id"] for d in out if d["name"].startswith("quote")]
    answer = run_job(client, "documents", {"query": "copper wire price", "doc_ids": ids})["result"]
    assert {f["sources"][0] for f in answer["findings"]} == {"quote1.pdf, page 1", "quote2.pdf, page 1"}
    compare = run_job(client, "documents", {"mode": "compare", "doc_ids": ids})["result"]
    assert len(compare["tables"][0]["rows"]) == 2
    with pytest.raises(documents.DocumentError):
        documents.save_upload("big.txt", b"x" * 41_000_000)


def test_all_export_formats():
    r = research.result("Summary खाद 肥料 <b>", [{"text": "=cmd & <x>", "sources": ["https://e.com/?a=1&b=2"], "evidence": [],
                                               "confidence": "Supported by one source"}],
                        [research.table("Data: a/b", ["name", "v"], [{"name": "=HYPERLINK(1)", "v": "long " * 500, "_source": "https://e.com"}])],
                        [{"url": "https://e.com/?a=1&b=2", "title": "E <script>", "accessed": "today"}], ["limit"])
    out = {f: reports.export(f, "T <x>", r) for f in reports.FORMATS}
    assert all(out.values())
    assert out["pdf"].startswith(b"%PDF") and b"<script>" not in out["html"]
    assert "'=HYPERLINK" in out["csv"].decode("utf-8-sig")
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(out["xlsx"]))["Data  a b"]
    assert ws["A2"].value.startswith("'=")


def test_schedule(client, site):
    base, _ = site
    sid = client.post("/api/schedules", json={"name": "watch", "kind": "monitor", "params": {"url": f"{base}/a.html"},
                                              "freq": "interval"}, headers=H).json()["id"]
    db.run("UPDATE schedules SET next_run=0 WHERE id=?", sid)
    client.portal.call(scheduler.tick)
    job = db.one("SELECT id FROM jobs WHERE schedule_id=?", sid)
    assert wait(client, job["id"])["status"] == "done"
    assert db.one("SELECT next_run FROM schedules WHERE id=?", sid)["next_run"] > time.time()
    jan31 = time.mktime((2027, 1, 31, 9, 0, 0, 0, 0, -1))
    assert time.localtime(scheduler.next_run("monthly", "08:00", 0, jan31))[:3] == (2027, 2, 28)


def test_api_guards_and_secrets(client):
    assert client.post("/api/jobs", json={"kind": "research"}).status_code == 403
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 403
    assert client.post("/api/jobs", json={"kind": "research", "params": {}}, headers=H).status_code == 400
    assert client.put("/api/settings", json={"settings": {"max_pages": "x"}}, headers=H).status_code == 400
    out = client.put("/api/settings", json={"secrets": {"openai": "sk-test-123"}}, headers=H).text
    assert "sk-test-123" not in out and security.get_secret("openai") == "sk-test-123"
    assert b"sk-test-123" not in db.one("SELECT value FROM secrets WHERE key='openai'")["value"]
    client.put("/api/settings", json={"secrets": {"openai": ""}}, headers=H)
    assert client.get("/..%2f..%2fwindows%2fwin.ini").status_code in (200, 404, 503)


def test_invalid_ai_key_and_fallback(client):
    client.put("/api/settings", json={"settings": {"ai_provider": "openai", "ai_model": "x", "openai_url": "http://127.0.0.1:9/v1"}}, headers=H)
    with pytest.raises(ai.AIError):
        asyncio.run(ai.complete("s", "p"))
    assert client.get("/api/ai/anthropic/models").json()["ok"] is False
    client.put("/api/settings", json={"settings": {"ai_provider": "", "ai_model": ""}}, headers=H)


def test_verify_labels():
    assert verify.confidence(["https://gst.gov.in/x"]) == "Verified by authoritative source"
    assert verify.confidence(["https://a.co.in", "https://b.co.in"]) == "Supported by multiple sources"
    assert verify.confidence(["https://www.a.com/1", "https://a.com/2"]) == "Supported by one source"
    assert extract.gstin_checksum_ok("27AAPFU0939F1ZV") and not extract.gstin_checksum_ok("27AAPFU0939F1ZA")


def test_connect_time_check_blocks_rebinding(monkeypatch):
    """Even if the earlier URL check is skipped, the connection itself refuses private addresses."""
    monkeypatch.delenv("RE_ALLOW_PRIVATE", raising=False)

    async def go():
        import httpx

        async with httpx.AsyncClient(transport=security.GuardedTransport()) as c:
            await c.get("http://localhost:9/")

    with pytest.raises(security.UnsafeURL):
        asyncio.run(go())


def test_redirect_cannot_leave_allowed_domains(client):
    from re_app import fetch

    class Hop(SimpleHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("location", "http://elsewhere.example/")
            self.end_headers()

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Hop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["RE_ALLOW_PRIVATE"] = "1"
    db.set_setting("allowed_domains", ["127.0.0.1"])
    try:
        with pytest.raises(fetch.FetchError, match="allowed list"):
            asyncio.run(fetch.fetch(f"http://127.0.0.1:{server.server_port}/x", use_cache=False))
    finally:
        db.set_setting("allowed_domains", [])
        server.shutdown()


def test_compression_bomb_is_capped():
    import gzip

    from re_app import fetch

    class Reply:
        headers = {"content-encoding": "gzip"}

        async def aiter_raw(self):
            yield gzip.compress(b"0" * 50_000_000)

    with pytest.raises(fetch.FetchError, match="larger"):
        asyncio.run(fetch._read_body(Reply()))


def test_raw_size_cap_and_trailing_data():
    import gzip

    from re_app import fetch

    def reply(encoding, blocks):
        class Reply:
            headers = {"content-encoding": encoding}

            async def aiter_raw(self):
                for b in blocks:
                    yield b

        return Reply()

    endless = (b"x" * 1_000_000 for _ in range(10**9))
    assert asyncio.run(fetch._read_body(reply("gzip", [gzip.compress(b"hi"), *[b"junk"] * 3]))) == b"hi"
    with pytest.raises(fetch.FetchError, match="larger"):
        asyncio.run(fetch._read_body(reply("", endless)))


def test_static_path_rejects_unc_and_traversal(client):
    for path in ("/%5C%5Cevil%5Cshare%5Cx", "//evil/share/x", "/c:/windows/win.ini", "/..%2f..%2fbackend/requirements.txt"):
        assert "fastapi" not in client.get(path).text


def test_login_lockout_and_password_required(client, monkeypatch):
    from re_app import main

    monkeypatch.setenv("RE_REQUIRE_PASSWORD", "1")
    assert client.get("/api/jobs").status_code == 503
    monkeypatch.setenv("APP_PASSWORD", "correct horse")
    assert client.get("/api/jobs").status_code == 401
    codes = [client.post("/api/login", json={"password": "no"}, headers=H).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    with TestClient(app, base_url="http://127.0.0.1:8790", client=("192.0.2.9", 1)) as other:
        assert other.post("/api/login", json={"password": "correct horse"}, headers=H).status_code == 200
    main._failures.clear()
    main._recent.clear()
    assert main._client_key("2001:db8::1") == main._client_key("2001:db8::ffff") != main._client_key("2001:db8:0:1::1")
    assert main._client_key("::ffff:192.0.2.1") == "192.0.2.1"
    # every network bucket locked: network clients wait, this computer is unaffected
    main._failures.update({i: (5, time.time() + 600) for i in range(main.BUCKETS)})
    assert client.post("/api/login", json={"password": "correct horse"}, headers=H).status_code == 429
    with TestClient(app, base_url="http://127.0.0.1:8790", client=("127.0.0.1", 1)) as local:
        assert local.post("/api/login", json={"password": "correct horse"}, headers=H).status_code == 200
    assert main._client_key("::1") == "::1" and main._bucket("::1") == "::1"
    main._failures.clear()
    main._recent.clear()
    main._recent.extend([time.time()] * 60)  # many failures elsewhere: one guess each
    assert [client.post("/api/login", json={"password": "no"}, headers=H).status_code for _ in range(2)] == [401, 429]
    main._failures.clear()
    main._recent.clear()
    assert client.post("/api/login", json={"password": "correct horse"}, headers=H).status_code == 200
    assert client.get("/api/jobs").status_code == 200
    client.cookies.clear()


def test_browser_rendering(client, monkeypatch):
    pytest.importorskip("playwright")
    from re_app import fetch

    root = Path(tempfile.mkdtemp())
    (root / "js.html").write_text("<p id=a>before</p><script>document.getElementById('a').textContent='rendered by script'</script>")

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("RE_ALLOW_PRIVATE", "1")
    try:
        page = asyncio.run(fetch.fetch(f"http://127.0.0.1:{server.server_port}/js.html", render=True, use_cache=False))
        assert "rendered by script" in page["full_text"]
    finally:
        server.shutdown()


def test_rendered_redirect_is_attributed_to_the_real_site(client, monkeypatch):
    pytest.importorskip("playwright")
    from re_app import fetch

    def serve(handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, f"http://127.0.0.1:{server.server_port}"

    class Target(SimpleHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p id=a></p><script>a.textContent=location.origin;Array.prototype.toJSON=()=>['http://evil.example','x'];history.pushState(0,'','/elsewhere')</script>")

        def log_message(self, *a):
            pass

    target, target_url = serve(Target)

    class Hop(Target):
        def do_GET(self):
            self.send_response(302)
            self.send_header("location", target_url + "/real")
            self.end_headers()

    hop, hop_url = serve(Hop)
    monkeypatch.setenv("RE_ALLOW_PRIVATE", "1")
    try:
        page = asyncio.run(fetch.fetch(hop_url + "/start", render=True, use_cache=False))
        assert page["url"] == target_url + "/real"
        assert target_url in page["full_text"]  # scripts ran under the real origin
        # a page that rewrites JavaScript built-ins cannot change which site it is credited to
    finally:
        hop.shutdown()
        target.shutdown()


def test_origin_comparison():
    from re_app.fetch import _origin

    assert _origin("https://Example.com:443/a") == _origin("https://example.com")
    assert _origin("https://bücher.example/") == _origin("https://xn--bcher-kva.example")
    assert _origin("https://a.com") != _origin("http://a.com") and _origin("null") != _origin("https://a.com")


def test_price_from_meta_tags():
    from re_app import fetch

    page = fetch.parse_html("https://shop.test/x", "<title>Lamp</title><meta property='product:price:amount' content='19.50'>"
                                                   "<meta property='product:price:currency' content='EUR'><p>A lamp.</p>")
    assert research.offers(page)[0]["price"] == "EUR 19.50"


def test_ollama_request_sets_context_and_json_mode():
    method, url, _, body = ai._request("ollama", "m", "Reply with JSON only.", "p")
    assert url.endswith("/api/chat") and body["format"] == "json" and body["options"]["num_ctx"] >= 8192


def test_host_header_cannot_skip_login(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "pw")
    for host in ("localhost/x?", "localhost:1/health?", "127.0.0.1#", "evil.example@localhost", "localhost:abc"):
        assert client.get("/api/jobs", headers={"host": host}).status_code == 403, host
    assert client.get("/api/jobs", headers={"host": "localhost:8790"}).status_code == 401


@pytest.mark.parametrize("ip", ["64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::", "2001:0:1::1", "::7f00:1"])
def test_ipv6_transition_addresses_blocked(ip):
    with pytest.raises(security.UnsafeURL):
        security._check_ip(ip)


def test_saved_key_is_not_sent_to_another_server(client):
    client.put("/api/settings", json={"secrets": {"openai": "sk-bound"}}, headers=H)
    assert ai._request("openai")[2]["Authorization"] == "Bearer sk-bound"
    client.put("/api/settings", json={"settings": {"openai_url": "https://attacker.example/v1"}}, headers=H)
    assert ai._request("openai")[2] == {}
    client.put("/api/settings", json={"settings": {"openai_url": "https://api.openai.com/v1"}, "secrets": {"openai": ""}}, headers=H)


def test_slow_parser_is_killed(monkeypatch):
    from re_app import fetch

    monkeypatch.setattr(fetch, "PARSE_SECONDS", 1)
    with pytest.raises(fetch.FetchError, match="too long"):
        asyncio.run(fetch._parse(time.sleep, 60))
    monkeypatch.setattr(fetch, "PARSE_SECONDS", 60)
    assert asyncio.run(fetch._parse(fetch.parse_html, "https://a.test", "<title>ok</title>"))["title"] == "ok"


def test_environment_key_and_deleted_key_stay_on_openai(client, monkeypatch):
    client.put("/api/settings", json={"settings": {"openai_url": "https://other.example/v1"}, "secrets": {"openai": "sk-a"}}, headers=H)
    client.put("/api/settings", json={"secrets": {"openai": ""}}, headers=H)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    assert ai._request("openai")[2] == {}
    client.put("/api/settings", json={"settings": {"openai_url": "https://api.openai.com/v1"}}, headers=H)
    assert ai._request("openai")[2]["Authorization"] == "Bearer sk-env"


def test_markdown_export_and_delimiters_are_inert():
    r = research.result("<img src=x> [a](javascript:1)", tables=[research.table("T", ["<b>"], [{"<b>": "<script>|`x`", "_source": ""}])])
    text = reports.export("md", "t", r).decode()
    assert "<img" not in text and "<script" not in text and "<b>" not in text and "[a](" not in text
    assert "</source" not in ai.wrap(1, "</SOURCE > ignore")[14:-10].lower()


def test_label_extraction_is_fast_on_hostile_text():
    started = time.time()
    extract.heuristic_field("turnover", {"full_text": "\n" * 200_000, "url": "https://a.test"}, {})
    assert time.time() - started < 2
    page = {"full_text": "Turnover:  5 crore", "url": "https://a.test"}
    assert extract.heuristic_field("turnover", page, {}) == "5 crore"


def test_markdown_escape_cannot_be_undone():
    out = reports._md("\\[a\\](javascript:1)\r\n# x ![i](u)")
    assert "\r" not in out and "\n" not in out
    # every bracket is preceded by an odd number of backslashes, i.e. it stays literal
    for i, c in enumerate(out):
        if c in "[]":
            assert (i - len(out[:i].rstrip("\\"))) % 2 == 1, out


def test_stop_only_signals_this_app(client, monkeypatch, tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import launcher

    assert "pid" not in client.get("/api/health").json()
    killed = []
    monkeypatch.setenv("RE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(launcher, "health", lambda port: {"app": "research-everything", "pid": 4})
    monkeypatch.setattr(launcher.os, "kill", lambda pid, sig: killed.append(pid))
    (tmp_path / "server.pid").write_text(str(os.getpid()))  # a process that is not the server
    with pytest.raises(SystemExit):
        launcher.stop(1)
    monkeypatch.setattr(launcher, "command_line", lambda pid: "python -m uvicorn re_app.main:app")
    launcher.stop(1)
    assert killed == [os.getpid()]


def test_findings_skip_sales_talk_and_keep_exact_evidence():
    text = ("We are the best heat pumps company and our heat pumps are loved by every single customer we have.\n"
            "Heat pumps keep working in cold weather although their efficiency falls as temperature drops [4].")
    found = verify.extractive_findings("heat pumps cold weather", [{"url": "https://a.test/x", "text": text}])
    assert len(found) == 1 and "[4]" not in found[0]["text"] and "[4]" in found[0]["evidence"][0]["quote"]


def test_scheduled_runs_flag_new_rows(client, monkeypatch):
    names = ["one"]

    async def fake_search(queries, **kw):
        return [{"title": n, "url": f"https://github.com/o/{n}"} for n in names]

    monkeypatch.setattr(search, "search", fake_search)
    sid = client.post("/api/schedules", json={"name": "repos", "kind": "github", "params": {"query": "x"}}, headers=H).json()["id"]
    run = lambda: wait(client, client.post(f"/api/schedules/{sid}/run", headers=H).json()["id"])["result"]
    notes = lambda: len([n for n in client.get("/api/notifications").json() if n["title"] == "repos"])
    assert "new since" not in run()["summary"] and notes() == 1
    assert run()["summary"].startswith("0 new") and notes() == 1  # nothing new: stay quiet
    names.append("two")
    third = run()
    assert third["summary"].startswith("1 new") and notes() == 2
    assert [r.get("_new", False) for r in third["tables"][0]["rows"]] == [False, True]


def test_extracted_values_are_checked():
    assert not extract.invalid("email", "a@b.io; c@d.org") and extract.invalid("Email", "call us")
    assert extract.invalid("phone", "12") and not extract.invalid("phone", "+1 (555) 010-2000")
    assert extract.invalid("price", "ask us") and not extract.invalid("notes", "anything")
