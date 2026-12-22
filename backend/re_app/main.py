"""FastAPI app: JSON API plus the built web UI."""
import asyncio
import hmac
import ipaddress
import json
import os
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import ai, config, db, documents, jobs, reports, scheduler, search, security


@asynccontextmanager
async def lifespan(app):
    db.init()
    (config.DATA / "server.pid").write_text(str(os.getpid()))  # what stop.bat / stop.sh signal
    jobs.mark_interrupted()
    task = asyncio.create_task(scheduler.loop())
    yield
    task.cancel()
    await jobs.shutdown()


app = FastAPI(title="Research Everything", version=config.VERSION, lifespan=lifespan)


SESSION_SECONDS = 7 * 86400
_sessions: dict[str, float] = {}  # token -> expiry; a restart signs everyone out
_failures: dict = {}  # bucket -> (failed attempts, locked until or last failure)
_recent: deque = deque(maxlen=200)  # times of recent failures from everyone
_bucket_secret = secrets.token_bytes(32)
FORGET_AFTER = 900
BUCKETS = 4096  # fixed size: memory stays bounded and the limit can never fill up and fail open


def _signed_in(token: str) -> bool:
    return _sessions.get(token, 0) > time.time()


HOST = re.compile(r"(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9._-]+))(?::\d{1,5})?")


@app.middleware("http")
async def guard(request: Request, call_next):
    found = HOST.fullmatch(request.headers.get("host") or "")
    host = (found[1] or found[2]).lower() if found else ""
    allowed = {"localhost", "127.0.0.1", "::1", *filter(None, os.getenv("RE_ALLOWED_HOSTS", "").split(","))}
    if host not in allowed:  # blocks DNS rebinding
        return JSONResponse({"detail": "Host not allowed (set RE_ALLOWED_HOSTS)"}, 403)
    path = request.scope["path"]  # what the router matches; request.url is rebuilt from the Host header
    if path.startswith("/api"):
        # a custom header cannot be sent cross-site without CORS, which we never enable
        if request.method not in ("GET", "HEAD") and request.headers.get("x-re") != "1":
            return JSONResponse({"detail": "Missing X-RE header"}, 403)
        if path != "/api/health":
            if os.getenv("APP_PASSWORD"):
                if path != "/api/login" and not _signed_in(request.cookies.get("re_session", "")):
                    return JSONResponse({"detail": "Login required"}, 401)
            elif os.getenv("RE_REQUIRE_PASSWORD") == "1":
                return JSONResponse({"detail": "Set APP_PASSWORD: this server is reachable from the network"}, 503)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


class Login(BaseModel):
    password: str


def _client_key(host: str) -> str:
    """One IPv6 user owns a whole /64, so count it as one client."""
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return host
    ip = getattr(ip, "ipv4_mapped", None) or ip  # ::ffff:a.b.c.d is that IPv4 client, not one shared /64
    if ip.is_loopback:
        return str(ip)
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)


def _bucket(client: str):
    """This computer has its own counter, so nobody on the network can lock its user out.
    Others are spread over keyed hash buckets an attacker cannot aim at."""
    if client in ("127.0.0.1", "::1"):
        return client
    return int.from_bytes(hmac.digest(_bucket_secret, client.encode(), "sha256")[:4], "big") % BUCKETS


@app.post("/api/login")
async def login(body: Login, request: Request, response: Response):
    # Lockout is per client bucket, so one stranger cannot lock everyone out. When failures pile
    # up from many addresses, each gets a single guess instead of five.
    # There is no await before the failure is recorded, so parallel requests cannot slip past.
    bucket = _bucket(_client_key(request.client.host if request.client else "?"))
    now = time.time()
    count, until = _failures.get(bucket, (0, 0.0))
    if until > now:
        raise HTTPException(429, f"Too many attempts. Try again in {int(until - now) + 1} seconds.")
    if now - until > FORGET_AFTER:
        count = 0
    password = os.getenv("APP_PASSWORD", "")
    if not password or not hmac.compare_digest(body.password.encode(), password.encode()):
        while _recent and now - _recent[0] > FORGET_AFTER:
            _recent.popleft()
        _recent.append(now)
        count += 1
        allowed = 5 if len(_recent) < 50 else 1
        _failures[bucket] = (count, now + min(900, 30 * 2 ** min(count - allowed, 5)) if count >= allowed else now)
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Wrong password")
    _failures.pop(bucket, None)
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.time() + SESSION_SECONDS
    response.set_cookie("re_session", token, httponly=True, samesite="strict", max_age=SESSION_SECONDS)
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"ok": True, "app": "research-everything", "version": config.VERSION}


def _need(table, id_):
    row = db.one(f"SELECT * FROM {table} WHERE id=?", id_)
    if not row:
        raise HTTPException(404, "Not found")
    return row


# ---------- jobs ----------

class NewJob(BaseModel):
    kind: str
    params: dict = Field(default_factory=dict)
    title: str = ""
    project_id: str = ""


JOB_COLS = "id, project_id, schedule_id, kind, title, status, progress, stage, error, created, updated"


@app.post("/api/jobs")
async def create_job(body: NewJob):
    try:
        job_id = jobs.create(body.kind, body.params, body.title, body.project_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit("job.create", f"{body.kind} {job_id}")
    return {"id": job_id}


@app.get("/api/jobs")
def list_jobs(kind: str = "", project_id: str = "", q: str = "", limit: int = 100):
    where, args = ["1=1"], []
    for col, val in (("kind", kind), ("project_id", project_id)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    if q:
        where.append("title LIKE ?")
        args.append(f"%{q}%")
    return db.q(f"SELECT {JOB_COLS} FROM jobs WHERE {' AND '.join(where)} ORDER BY created DESC LIMIT ?", *args, min(limit, 500))


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = _need("jobs", job_id)
    for key in ("params", "plan", "result"):
        job[key] = json.loads(job[key]) if job[key] else None
    if job["result"]:
        job["result"].pop("content", None)
    job["events"] = db.q("SELECT ts, level, msg FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT 200", job_id)[::-1]
    return job


@app.post("/api/jobs/{job_id}/{action}")
async def job_action(job_id: str, action: Literal["cancel", "retry"]):
    job = _need("jobs", job_id)
    if action == "cancel":
        jobs.cancel(job_id)
    elif job["status"] not in ("queued", "running"):
        jobs.retry(job_id)
    return {"ok": True}


class Move(BaseModel):
    project_id: str


@app.patch("/api/jobs/{job_id}")
def move_job(job_id: str, body: Move):
    db.run("UPDATE jobs SET project_id=? WHERE id=?", body.project_id, job_id)
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    jobs.cancel(job_id)
    db.run("DELETE FROM jobs WHERE id=?", job_id)
    db.run("DELETE FROM job_events WHERE job_id=?", job_id)
    db.audit("job.delete", job_id)
    return {"ok": True}


@app.get("/api/jobs/{job_id}/export/{fmt}")
def export_job(job_id: str, fmt: str):
    job = _need("jobs", job_id)
    if fmt not in reports.FORMATS or not job["result"]:
        raise HTTPException(400, "Nothing to export or unknown format")
    result = json.loads(job["result"])
    result.pop("content", None)
    name = re.sub(r"[^A-Za-z0-9]+", "-", job["title"]).strip("-")[:60] or "research"
    return Response(reports.export(fmt, job["title"], result), media_type=reports.FORMATS[fmt],
                    headers={"Content-Disposition": f'attachment; filename="{name}.{fmt}"'})


# ---------- live search ----------

class Query(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    vertical: Literal["web", "news", "images", "videos"] = "web"
    provider: str = ""
    timelimit: str = ""
    region: str = ""
    language: str = ""
    site: str = ""
    limit: int = Field(20, ge=1, le=50)


@app.post("/api/search")
async def live_search(body: Query):
    opts = {k: v for k, v in body.model_dump().items() if k in ("vertical", "timelimit", "region", "language", "site") and v}
    errors = []
    try:
        results = await search.search([body.query], body.limit, opts, [body.provider] if body.provider else None,
                                      log=lambda level, msg: errors.append(msg))
    except search.SearchError as e:
        raise HTTPException(502, str(e))
    return {"results": results, "warnings": errors}


# ---------- documents ----------

@app.get("/api/documents")
def list_documents():
    return db.q("SELECT id, project_id, name, pages, size, status, error, created FROM documents ORDER BY created DESC")


@app.post("/api/documents")
async def upload(files: list[UploadFile], project_id: str = ""):
    if len(files) > 100:
        raise HTTPException(400, "Upload at most 100 files at a time")
    out = []
    limit = db.settings()["max_file_mb"] * 1_000_000
    for f in files:
        data = await f.read(limit + 1)
        try:
            record = await asyncio.to_thread(documents.save_upload, f.filename or "file", data, project_id)
            out.append({k: record[k] for k in ("id", "name", "status", "error")})
        except documents.DocumentError as e:
            out.append({"id": "", "name": f.filename, "status": "failed", "error": str(e)})
    db.audit("document.upload", len(out))
    return out


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    documents.delete(doc_id)
    db.audit("document.delete", doc_id)
    return {"ok": True}


# ---------- settings & providers ----------

SECRET_NAMES = [*(k for k, v in ai.PROVIDERS.items() if v["key"]), "brave", "github", "semanticscholar"]


@app.get("/api/settings")
def get_settings():
    return {"settings": db.settings(), "secrets": {n: bool(security.get_secret(n)) for n in SECRET_NAMES},
            "ai_providers": {k: v["label"] for k, v in ai.PROVIDERS.items()}, "search_providers": list(search.PROVIDERS)}


class SettingsIn(BaseModel):
    settings: dict = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    for key, value in body.settings.items():
        default = config.DEFAULTS.get(key)
        if key not in config.DEFAULTS:
            raise HTTPException(400, f"Unknown setting {key}")
        ok = isinstance(value, (int, float)) if isinstance(default, (int, float)) else isinstance(value, type(default))
        if not ok or isinstance(default, (int, float)) and value < 0:
            raise HTTPException(400, f"Invalid value for {key}")
        db.set_setting(key, value)
    for name, value in body.secrets.items():
        if name not in SECRET_NAMES:
            raise HTTPException(400, f"Unknown secret {name}")
        security.set_secret(name, value.strip())
        if name == "openai":
            if value.strip():
                db.set_setting("openai_key_origin", ai.origin(db.settings()["openai_url"]))
            else:
                db.run("DELETE FROM settings WHERE key='openai_key_origin'")
        db.audit("secret.set" if value else "secret.delete", name)
    return get_settings()


@app.get("/api/ai/{provider}/models")
async def models(provider: str):
    if provider not in ai.PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    try:
        return {"ok": True, "models": await ai.list_models(provider)}
    except ai.AIError as e:
        return {"ok": False, "error": str(e), "models": []}


@app.get("/api/dashboard")
def dashboard():
    count = lambda sql: db.one(sql)["n"]
    s = db.settings()
    return {
        "counts": {"jobs": count("SELECT count(*) n FROM jobs"), "completed": count("SELECT count(*) n FROM jobs WHERE status='done'"),
                   "documents": count("SELECT count(*) n FROM documents"), "projects": count("SELECT count(*) n FROM projects")},
        "active": db.q(f"SELECT {JOB_COLS} FROM jobs WHERE status IN ('queued','running') ORDER BY created DESC"),
        "recent": db.q(f"SELECT {JOB_COLS} FROM jobs ORDER BY created DESC LIMIT 8"),
        "projects": db.q("SELECT * FROM projects ORDER BY created DESC LIMIT 6"),
        "schedules": db.q("SELECT id, name, kind, next_run, paused FROM schedules ORDER BY next_run LIMIT 6"),
        "search_providers": s["search_providers"], "ai": {"provider": s["ai_provider"], "model": s["ai_model"]},
        "usage": db.q("SELECT provider, model, count(*) calls, sum(tokens_in) tokens_in, sum(tokens_out) tokens_out FROM usage GROUP BY 1,2"),
    }


@app.get("/api/audit")
def audit_log():
    return db.q("SELECT ts, action, detail FROM audit ORDER BY id DESC LIMIT 200")


# ---------- projects, saved items, templates ----------

class Project(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tags: str = ""
    notes: str = ""


@app.get("/api/projects")
def projects():
    return db.q("SELECT p.*, (SELECT count(*) FROM jobs j WHERE j.project_id=p.id) jobs FROM projects p ORDER BY created DESC")


@app.post("/api/projects")
def create_project(body: Project):
    pid = db.new_id()
    db.insert("projects", id=pid, created=db.now(), **body.model_dump())
    return {"id": pid}


@app.put("/api/projects/{pid}")
def update_project(pid: str, body: Project):
    _need("projects", pid)
    db.run("UPDATE projects SET name=?, tags=?, notes=? WHERE id=?", body.name, body.tags, body.notes, pid)
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    db.run("UPDATE jobs SET project_id='' WHERE project_id=?", pid)
    db.run("DELETE FROM items WHERE project_id=?", pid)
    db.run("DELETE FROM projects WHERE id=?", pid)
    db.audit("project.delete", pid)
    return {"ok": True}


class Item(BaseModel):
    project_id: str
    type: Literal["url", "note", "finding"]
    title: str = ""
    url: str = ""
    content: str = ""
    tags: str = ""


@app.get("/api/projects/{pid}/items")
def items(pid: str):
    return db.q("SELECT * FROM items WHERE project_id=? ORDER BY created DESC", pid)


@app.post("/api/items")
def add_item(body: Item):
    _need("projects", body.project_id)
    iid = db.new_id()
    db.insert("items", id=iid, created=db.now(), **body.model_dump())
    return {"id": iid}


@app.delete("/api/items/{iid}")
def delete_item(iid: str):
    db.run("DELETE FROM items WHERE id=?", iid)
    return {"ok": True}


class Template(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    fields: str = Field(min_length=1, max_length=1000)


@app.get("/api/templates")
def templates():
    return db.q("SELECT * FROM templates ORDER BY name")


@app.post("/api/templates")
def add_template(body: Template):
    tid = db.new_id()
    db.insert("templates", id=tid, **body.model_dump())
    return {"id": tid}


@app.delete("/api/templates/{tid}")
def delete_template(tid: str):
    db.run("DELETE FROM templates WHERE id=?", tid)
    return {"ok": True}


# ---------- schedules & notifications ----------

class Schedule(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    kind: str
    params: dict
    freq: Literal["daily", "weekly", "monthly", "interval"] = "daily"
    at: str = Field("08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    every_minutes: int = Field(60, ge=5, le=100000)


@app.get("/api/schedules")
def schedules():
    out = db.q("SELECT * FROM schedules ORDER BY created DESC")
    for s in out:
        s["params"] = json.loads(s["params"])
        s["runs"] = db.q("SELECT id, status, created FROM jobs WHERE schedule_id=? ORDER BY created DESC LIMIT 5", s["id"])
    return out


@app.post("/api/schedules")
def add_schedule(body: Schedule):
    if body.kind not in jobs.research.HANDLERS:
        raise HTTPException(400, "Unknown job type")
    sid = db.new_id()
    db.insert("schedules", id=sid, name=body.name, kind=body.kind, params=json.dumps(body.params), freq=body.freq, at=body.at,
              every_minutes=body.every_minutes, next_run=scheduler.next_run(body.freq, body.at, body.every_minutes, db.now()),
              paused=0, created=db.now())
    return {"id": sid}


@app.post("/api/schedules/{sid}/{action}")
async def schedule_action(sid: str, action: Literal["pause", "resume", "run"]):
    s = _need("schedules", sid)
    if action == "run":
        try:
            return {"id": jobs.create(s["kind"], json.loads(s["params"]), title=s["name"], schedule_id=sid)}
        except ValueError as e:
            raise HTTPException(400, str(e))
    nxt = scheduler.next_run(s["freq"], s["at"], s["every_minutes"], db.now()) if action == "resume" else s["next_run"]
    db.run("UPDATE schedules SET paused=?, next_run=? WHERE id=?", int(action == "pause"), nxt, sid)
    return {"ok": True}


@app.delete("/api/schedules/{sid}")
def delete_schedule(sid: str):
    db.run("DELETE FROM schedules WHERE id=?", sid)
    return {"ok": True}


@app.get("/api/notifications")
def notifications():
    return db.q("SELECT * FROM notifications ORDER BY id DESC LIMIT 50")


@app.post("/api/notifications/read")
def read_notifications():
    db.run("UPDATE notifications SET read=1")
    return {"ok": True}


# ---------- web UI ----------

@app.get("/{path:path}")
def ui(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Unknown API route")
    root = config.STATIC.resolve()
    # check the text first: touching a UNC or drive path on Windows can leak the user's credentials
    safe = path and not any(c in path for c in "\\:\0") and not path.startswith("/") and ".." not in path.split("/")
    if safe:
        target = (root / path).resolve()
        if target.is_relative_to(root) and target.is_file():
            return FileResponse(target)
    if (root / "index.html").is_file():
        return FileResponse(root / "index.html")
    return JSONResponse({"detail": "UI not built. Run install.bat"}, 503)
