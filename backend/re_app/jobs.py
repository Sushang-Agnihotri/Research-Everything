"""Persisted asyncio job queue with progress, cancel, retry and resume."""
import asyncio
import json

from . import db, research

MAX_RUNNING = 2
_tasks: dict[str, asyncio.Task] = {}
_slots: asyncio.Semaphore | None = None


class Context:
    def __init__(self, job_id, title):
        self.id, self.title = job_id, title

    def log(self, level, msg):
        db.insert("job_events", job_id=self.id, ts=db.now(), level=level, msg=str(msg)[:600])

    def progress(self, pct):
        db.run("UPDATE jobs SET progress=?, updated=? WHERE id=?", int(pct), db.now(), self.id)

    def stage(self, name, pct):
        db.run("UPDATE jobs SET stage=?, progress=?, updated=? WHERE id=?", name[:200], int(pct), db.now(), self.id)

    def plan(self, plan):
        db.run("UPDATE jobs SET plan=? WHERE id=?", json.dumps(plan), self.id)


def _finish(job_id, status, **fields):
    sets = "".join(f", {k}=?" for k in fields)
    db.run(f"UPDATE jobs SET status=?, updated=?{sets} WHERE id=?", status, db.now(), *fields.values(), job_id)


def _key(row):
    return str(row.get("website") or row.get("url") or row.get("title") or "").rstrip("/").lower()


def mark_new(schedule_id, job_id, out) -> int | None:
    """Flag rows that no earlier run of this schedule returned. None on the first run."""
    earlier = db.q("SELECT result FROM jobs WHERE schedule_id=? AND id<>? AND status='done'", schedule_id, job_id)
    if not earlier:
        return None
    seen = {_key(row) for e in earlier for t in json.loads(e["result"])["tables"] for row in t["rows"]}
    count = 0
    for t in out["tables"]:
        for row in t["rows"]:
            if _key(row) and _key(row) not in seen:
                row["_new"] = True
                count += 1
    return count


def notify(title, body, job_id=""):
    db.insert("notifications", ts=db.now(), title=title[:200], body=body[:500], job_id=job_id)


async def _run(job_id):
    global _slots
    _slots = _slots or asyncio.Semaphore(MAX_RUNNING)
    job = None
    try:
        async with _slots:
            job = db.one("SELECT * FROM jobs WHERE id=?", job_id)
            if not job:
                return
            _finish(job_id, "running", error=None)
            ctx = Context(job_id, job["title"])
            out = await research.HANDLERS[job["kind"]](json.loads(job["params"]), ctx)
            fresh = None
            if job["schedule_id"] and job["kind"] not in ("monitor", "crawl", "documents"):
                fresh = mark_new(job["schedule_id"], job_id, out)
                if fresh is not None:
                    out["summary"] = f"{fresh} new since earlier runs. {out['summary']}"
            _finish(job_id, "done", progress=100, stage="Finished", result=json.dumps(out))
            quiet = fresh == 0 or job["kind"] == "monitor" and not out.get("changed")
            if job["schedule_id"] and not quiet:
                notify(job["title"], out["summary"], job_id)
    except asyncio.CancelledError:
        _finish(job_id, "cancelled", stage="Cancelled")
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"[:500]
        Context(job_id, "").log("error", msg)
        _finish(job_id, "failed", stage="Failed", error=msg)
        if job and job["schedule_id"]:
            notify(f"Failed: {job['title']}", msg, job_id)
    finally:
        _tasks.pop(job_id, None)


def start(job_id):
    if job_id not in _tasks:
        _tasks[job_id] = asyncio.create_task(_run(job_id))


def create(kind, params, title="", project_id="", schedule_id="") -> str:
    if kind not in research.HANDLERS:
        raise ValueError(f"Unknown job type {kind}")
    needs = {"research": "query", "company": "query", "product": "query", "academic": "query", "github": "query",
             "crawl": "url", "monitor": "url"}.get(kind)
    if needs and not str(params.get(needs, "")).strip():
        raise ValueError(f"'{needs}' is required")
    job_id = db.new_id()
    title = title or str(params.get("query") or params.get("url") or f"{kind} job")[:150]
    now = db.now()
    db.insert("jobs", id=job_id, project_id=project_id, schedule_id=schedule_id, kind=kind, title=title,
              params=json.dumps(params), status="queued", progress=0, stage="Queued", created=now, updated=now)
    start(job_id)
    return job_id


def cancel(job_id):
    task = _tasks.get(job_id)
    if task:
        task.cancel()
    db.run("UPDATE jobs SET status='cancelled', stage='Cancelled' WHERE id=? AND status IN ('queued','running')", job_id)


def retry(job_id):
    """Run again in place. Pages already fetched come from the cache, so this also resumes interrupted work."""
    db.run("DELETE FROM job_events WHERE job_id=?", job_id)
    db.run("UPDATE jobs SET status='queued', progress=0, stage='Queued', error=NULL, result=NULL WHERE id=?", job_id)
    start(job_id)


def mark_interrupted():
    db.run("UPDATE jobs SET status='interrupted', stage='Interrupted by restart - press Resume' WHERE status IN ('queued','running')")


async def shutdown():
    for t in list(_tasks.values()):
        t.cancel()
    await asyncio.gather(*_tasks.values(), return_exceptions=True)
