"""Read assignment due dates from a Canvas calendar feed (iCal) and sync them to Notion. No LLM involved."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar

from .config import TZ, env

LOCAL = ZoneInfo(TZ)


def fetch(url: str) -> bytes:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.content


def parse(ics: bytes, now: datetime | None = None, days_ahead: int = 60) -> list[dict]:
    """Turn assignment events into to-dos, from now to `days_ahead` days out (past due dates are skipped)."""
    now = now or datetime.now(LOCAL)
    start, end = now, now + timedelta(days=days_ahead)
    tasks = []
    for ev in Calendar.from_ical(ics).walk("VEVENT"):
        uid = str(ev.get("UID", ""))
        if "assignment" not in uid:
            continue  # class sessions and other events are not to-dos
        dt = ev.decoded("DTSTART") if ev.get("DTSTART") else None
        if dt is None:
            continue
        if isinstance(dt, datetime):
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(LOCAL)
            cmp, due = dt, dt.isoformat(timespec="minutes")
        else:  # all-day event = due that day
            cmp = datetime.combine(dt, datetime.max.time(), LOCAL)
            due = dt.isoformat()
        if not (start <= cmp <= end):
            continue
        summary = str(ev.get("SUMMARY", "")).strip()
        m = re.match(r"^(.*?)\s*\[([^\]]+)\]\s*$", summary)
        title, course = (m.group(1), m.group(2)) if m else (summary, "")
        tasks.append({
            "title": f"{title} ({course})" if course else title,
            "due": due,
            "source": "canvas",
            "source_id": f"canvas:{uid}",
            "link": str(ev.get("URL", "")) or None,
            "note": course,
        })
    tasks.sort(key=lambda t: t["due"])
    return tasks


def sync(notion, url: str | None = None) -> dict:
    url = url or env("CANVAS_ICS_URL")
    if not url:
        return {"skipped": "CANVAS_ICS_URL not set"}
    days = int(env("CANVAS_DAYS_AHEAD", "60"))
    counts = {"created": 0, "updated": 0, "skipped": 0}
    for t in parse(fetch(url), days_ahead=days):
        counts[notion.upsert(t, update_due=True)] += 1
    return counts
