"""Offline tests for the deterministic parts (no network, no Notion, no Whisper).

Run:  .venv/Scripts/python tests/test_offline.py   (macOS: .venv/bin/python tests/test_offline.py)
"""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pa import calls, canvas, notion  # noqa: E402
from pa.__main__ import validate  # noqa: E402

NY = ZoneInfo("America/New_York")

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Instructure//Canvas//EN
BEGIN:VEVENT
UID:event-assignment-111
DTSTART:20261125T045900Z
SUMMARY:Policy Memo 2 [API-101]
URL:https://canvas.example.edu/courses/1/assignments/111
END:VEVENT
BEGIN:VEVENT
UID:event-assignment-222
DTSTART;VALUE=DATE:20261201
SUMMARY:Problem Set 5 [ECON-200]
URL:https://canvas.example.edu/courses/2/assignments/222
END:VEVENT
BEGIN:VEVENT
UID:event-calendar-event-333
DTSTART:20261123T150000Z
SUMMARY:Lecture [API-101]
END:VEVENT
BEGIN:VEVENT
UID:event-assignment-444
DTSTART:20261119T220000Z
SUMMARY:Already past [API-101]
END:VEVENT
END:VCALENDAR
"""


def test_canvas_parse():
    tasks = canvas.parse(ICS, now=datetime(2026, 11, 20, 9, 0, tzinfo=NY))
    assert [t["source_id"] for t in tasks] == ["canvas:event-assignment-111", "canvas:event-assignment-222"]
    assert tasks[0]["due"] == "2026-11-24T23:59-05:00"  # UTC converted to local time
    assert tasks[0]["title"] == "Policy Memo 2 (API-101)"
    assert tasks[1]["due"] == "2026-12-01"  # all-day event keeps the date


class FakeNotion(notion.Notion):
    """Notion stand-in that keeps pages in memory."""

    def __init__(self, lang="ko"):
        self.db_id, self.pages, self.L = "db", {}, notion.LABELS[lang]

    def _text(self, rt):
        return "".join(x["text"]["content"] for x in rt)

    def _req(self, method, path, **kw):
        body, L = kw.get("json", {}), self.L
        if path.endswith("/query"):
            key = body["filter"]["rich_text"]["equals"]
            hits = [p for p in self.pages.values() if self._text(p["properties"][L["key"]]["rich_text"]) == key]
            return {"results": [self._as_read(h) for h in hits[:1]]}
        if method == "POST" and path == "/pages":
            pid = f"p{len(self.pages)}"
            self.pages[pid] = {"id": pid, "properties": body["properties"]}
            return {"id": pid}
        if method == "PATCH":
            pid = path.split("/")[-1]
            self.pages[pid]["properties"].update(body["properties"])
            return {"id": pid}
        raise AssertionError(path)

    def _as_read(self, p):
        L, props = self.L, p["properties"]
        due = props[L["due"]]["date"]
        if due and "T" in due["start"]:  # Notion echoes seconds and offset
            due = {"start": due["start"] + ":00.000-05:00"}
        return {"id": p["id"], "properties": {
            L["due"]: {"date": due},
            L["title"]: {"title": [{"plain_text": self._text(props[L["title"]]["title"])}]},
        }}


def test_upsert_dedupe_and_due_update():
    for lang in ("ko", "en"):
        fn = FakeNotion(lang)
        tasks = canvas.parse(ICS, now=datetime(2026, 11, 20, 9, 0, tzinfo=NY))
        assert [fn.upsert(t, update_due=True) for t in tasks] == ["created", "created"]
        assert [fn.upsert(t, update_due=True) for t in tasks] == ["skipped", "skipped"]
        moved = dict(tasks[1], due="2026-12-03")
        assert fn.upsert(moved, update_due=True) == "updated"
        assert fn.pages["p1"]["properties"][fn.L["due"]]["date"]["start"] == "2026-12-03"
        assert fn.pages["p1"]["properties"][fn.L["done"]] == {"checkbox": False}  # never un-ticks
        mail = {"title": "Reply to Prof. X", "source": "gmail", "source_id": "gmail:m:1"}
        assert fn.upsert(mail) == "created" and fn.upsert(mail) == "skipped"


def test_sources_and_validation():
    for label, code in [("전화", "call"), ("Call", "call"), ("학교메일", "outlook"), ("Outlook", "outlook"),
                        ("Gmail", "gmail"), ("canvas", "canvas")]:
        assert notion.canonical_source(label) == code
    assert notion.canonical_source("whatsapp") is None
    ok = {"title": "x", "source": "call", "source_id": "call:a:1", "due": "2026-11-24T14:00-05:00"}
    assert validate(ok) is None
    assert validate(dict(ok, due="next Tuesday"))  # free-text dates are rejected
    assert validate(dict(ok, source="whatsapp"))


def test_misc_parsing():
    assert notion.page_id_from("https://www.notion.so/My-Page-1a2b3c4d5e6f70819a0b1c2d3e4f5a6b?pvs=4") \
        == "1a2b3c4d5e6f70819a0b1c2d3e4f5a6b"
    assert calls.parse_name("통화 녹음 홍길동_261120_143015") == ("홍길동", "2026-11-20T14:30")
    assert calls.parse_name("Call recording John Doe_261120_101500") == ("John Doe", "2026-11-20T10:15")
    assert calls.parse_name("random") == ("", "")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
    print("all tests passed")
