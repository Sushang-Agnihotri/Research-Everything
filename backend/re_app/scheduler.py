"""Daily / weekly / monthly / every-N-minutes schedules, checked in the app process."""
import asyncio
import calendar
import datetime as dt
import json
import logging

from . import db, jobs

FREQS = ("daily", "weekly", "monthly", "interval")


def next_run(freq: str, at: str, every_minutes: int, after: float) -> float:
    """at is local HH:MM. weekly/monthly keep the weekday/day of `after`'s first run."""
    start = dt.datetime.fromtimestamp(after)
    if freq == "interval":
        return after + max(5, every_minutes) * 60
    hour, minute = map(int, at.split(":"))
    day = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day > start:
        return day.timestamp()
    if freq == "daily":
        day += dt.timedelta(days=1)
    elif freq == "weekly":
        day += dt.timedelta(days=7)
    else:
        year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
        day = day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))
    return day.timestamp()


def tick():
    for s in db.q("SELECT * FROM schedules WHERE paused=0 AND next_run<=?", db.now()):
        db.run("UPDATE schedules SET next_run=? WHERE id=?", next_run(s["freq"], s["at"], s["every_minutes"], db.now()), s["id"])
        if db.one("SELECT 1 FROM jobs WHERE schedule_id=? AND status IN ('queued','running')", s["id"]):
            continue  # previous run still going
        try:
            jobs.create(s["kind"], json.loads(s["params"]), title=s["name"], schedule_id=s["id"])
        except Exception as e:
            jobs.notify(f"Schedule failed: {s['name']}", str(e))


async def loop():
    while True:
        try:
            tick()
        except Exception:
            logging.exception("scheduler tick failed")
        await asyncio.sleep(20)
