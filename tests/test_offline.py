"""Offline tests for the deterministic parts (no network, no Notion, no Whisper).

Run:  .venv/Scripts/python tests/test_offline.py   (macOS: .venv/bin/python tests/test_offline.py)
"""
import sys
from datetime import date, datetime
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


class FakeNotion(notion.Notion):
    """Notion stand-in that keeps pages in memory and evaluates the filters this app sends."""

    def __init__(self, lang="ko"):
        self.db_id, self.pages, self.L, self.blocks = "db", {}, notion.LABELS[lang], {}
        self.created_time = "2026-11-20T12:00:00.000Z"

    # --- storage helpers
    @staticmethod
    def _rt(rt):
        return [dict(x, plain_text=x["text"]["content"]) for x in rt]

    def _store(self, props):
        out = {}
        for k, v in props.items():
            if "title" in v:
                out[k] = {"title": self._rt(v["title"])}
            elif "rich_text" in v:
                out[k] = {"rich_text": self._rt(v["rich_text"])}
            else:
                out[k] = v
        return out

    def _match(self, page, f):
        if "or" in f:
            return any(self._match(page, x) for x in f["or"])
        if "and" in f:
            return all(self._match(page, x) for x in f["and"])
        p = page["properties"].get(f["property"], {})
        if "rich_text" in f:
            text = notion._plain(p.get("rich_text"))
            cond = f["rich_text"]
            return text == cond["equals"] if "equals" in cond else cond["contains"] in text
        if "checkbox" in f:
            return bool(p.get("checkbox")) == f["checkbox"]["equals"]
        if "select" in f:
            name = (p.get("select") or {}).get("name")
            cond = f["select"]
            return name == cond["equals"] if "equals" in cond else name != cond["does_not_equal"]
        raise AssertionError(f)

    def _req(self, method, path, **kw):
        body = kw.get("json", {})
        if path.endswith("/query"):
            hits = [p for p in self.pages.values() if self._match(p, body.get("filter", {"and": []}))]
            return {"results": hits[: body.get("page_size", 100)], "has_more": False}
        if method == "POST" and path == "/pages":
            pid = f"p{len(self.pages)}"
            self.pages[pid] = {"id": pid, "created_time": self.created_time, "properties": self._store(body["properties"])}
            return {"id": pid}
        if method == "PATCH" and path.startswith("/pages/"):
            pid = path.split("/")[-1]
            self.pages[pid]["properties"].update(self._store(body["properties"]))
            return {"id": pid}
        if method == "PATCH" and path.startswith("/blocks/"):
            self.blocks.setdefault(path.split("/")[2], []).extend(body["children"])
            return {}
        raise AssertionError((method, path))

    def get(self, key):
        return self.summary(self.find(key))


def test_canvas_parse():
    tasks = canvas.parse(ICS, now=datetime(2026, 11, 20, 9, 0, tzinfo=NY))
    assert [t["source_id"] for t in tasks] == ["canvas:event-assignment-111", "canvas:event-assignment-222"]
    assert tasks[0]["due"] == "2026-11-24T23:59-05:00"  # UTC converted to local time
    assert tasks[0]["title"] == "Policy Memo 2 (API-101)"
    assert tasks[1]["due"] == "2026-12-01"  # all-day event keeps the date


def test_upsert_dedupe_and_due_update():
    for lang in ("ko", "en"):
        fn = FakeNotion(lang)
        tasks = canvas.parse(ICS, now=datetime(2026, 11, 20, 9, 0, tzinfo=NY))
        assert [fn.upsert(t, update_due=True) for t in tasks] == ["created", "created"]
        assert [fn.upsert(t, update_due=True) for t in tasks] == ["skipped", "skipped"]
        moved = dict(tasks[1], due="2026-12-03")
        assert fn.upsert(moved, update_due=True) == "updated"
        s = fn.get(tasks[1]["source_id"])
        assert s["due"] == "2026-12-03" and not s["done"]          # never un-ticks
        assert "12/01 → 12/03" in notion._plain(fn.find(tasks[1]["source_id"])["properties"][fn.L["history"]]["rich_text"])
        mail = {"title": "Reply to Prof. X", "source": "gmail", "source_id": "gmail:m:1"}
        assert fn.upsert(mail) == "created" and fn.upsert(mail) == "skipped"


def test_update_cancel_merge_close():
    fn = FakeNotion("en")
    fn.upsert({"title": "Submit memo", "source": "outlook", "source_id": "outlook:a:1", "due": "2026-12-01"})
    # 1. a later email moves the deadline
    r = fn.apply({"action": "update", "target": "outlook:a:1", "due": "2026-12-04",
                  "reason": "deadline extended", "source": "outlook", "source_id": "outlook:b:1"})
    assert r == "updated" and fn.get("outlook:a:1")["due"] == "2026-12-04"
    assert fn.apply({"action": "update", "target": "outlook:a:1", "due": "2026-12-04",
                     "source_id": "outlook:b:1"}) == "skipped"           # same message twice
    assert fn.upsert({"title": "Submit memo", "source": "outlook", "source_id": "outlook:b:1"}) == "skipped"
    # 2. the same request arrives by phone -> merged, found by either ID
    assert fn.apply({"action": "merge", "target": "outlook:a:1", "source": "call",
                     "source_id": "call:rec.m4a:1", "reason": "also asked on the phone"}) == "merged"
    assert fn.find("call:rec.m4a:1")["id"] == fn.find("outlook:a:1")["id"]
    assert fn.get("outlook:a:1")["linked_ids"] == ["outlook:b:1", "call:rec.m4a:1"]
    # alias match is exact: a longer ID with the same prefix does not match
    assert fn.find("call:rec.m4a:10") is None
    # 3. cancelled -> leaves the open list, kept in Notion with its history
    assert fn.apply({"action": "cancel", "target": "call:rec.m4a:1", "reason": "no longer needed"}) == "cancelled"
    assert fn.open_tasks() == []
    assert fn.get("outlook:a:1")["status"] == "cancelled"
    assert fn.apply({"action": "cancel", "target": "nope:1"}) == "missing"


def test_merge_two_existing_duplicates():
    fn = FakeNotion("ko")
    # the duplicate is stored first, so a lookup that ignored status would return it
    fn.upsert({"title": "HKS 동문 프로그램 신청 여부 정하기", "source": "outlook", "source_id": "outlook:b:1",
               "due": "2026-12-07"})
    fn.upsert({"title": "동문 커리어 프로그램 신청 여부 정하기", "source": "outlook", "source_id": "outlook:a:1",
               "due": "2026-12-04"})
    assert fn.apply({"action": "merge", "target": "outlook:a:1", "source": "outlook", "source_id": "outlook:b:1",
                     "reason": "같은 프로그램(다른 메일은 12/7)"}) == "merged"
    left = fn.open_tasks()
    assert [t["source_id"] for t in left] == ["outlook:a:1"] and left[0]["due"] == "2026-12-04"
    assert left[0]["linked_ids"] == ["outlook:b:1"]
    assert fn.get("outlook:b:1")["source_id"] == "outlook:a:1"          # the old ID now finds the kept one
    dup = [fn.summary(p) for p in fn.pages.values() if fn.summary(p)["source_id"] == "outlook:b:1"][0]
    assert dup["status"] == "cancelled"


def test_promises_and_follow_ups():
    fn = FakeNotion("ko")
    fn.upsert({"title": "설문 데이터 보내기", "source": "gmail", "source_id": "gmail:sent:1",
               "status": "waiting", "owner": "Alex", "due": "2026-11-27"})
    fn.upsert({"title": "예산 숫자 알려주기", "source": "call", "source_id": "call:x:1",
               "status": "waiting", "owner": "Sam"})                     # no date: chased after 3 days
    fn.upsert({"title": "안건 보내기", "source": "call", "source_id": "call:y:1",
               "status": "waiting", "owner": "지수", "due": "2026-12-10"})  # not due yet
    assert fn.chase_overdue(date(2026, 11, 22)) == []                    # nothing late yet
    made = fn.chase_overdue(date(2026, 11, 28))
    assert sorted(m["waiting_on"] for m in made) == ["Alex", "Sam"]
    assert fn.get("gmail:sent:1")["status"] == "overdue"
    follow = fn.get("followup:gmail:sent:1")
    assert follow["title"] == "Alex에게 '설문 데이터 보내기' 확인하기" and follow["due"] == "2026-11-28"
    assert follow["source"] == "followup" and follow["status"] == "todo"
    assert fn.chase_overdue(date(2026, 11, 29)) == []                    # no second follow-up
    # the reply arrives -> close the waiting item
    assert fn.apply({"action": "close", "target": "gmail:sent:1", "source_id": "gmail:reply:1",
                     "reason": "data received"}) == "closed"
    assert fn.get("gmail:sent:1")["done"]


def test_briefing_blocks():
    fn = FakeNotion("en")
    fn.upsert({"title": "Advising meeting", "source": "meeting", "source_id": "meeting:ev1",
               "due": "2026-12-03T10:00-05:00"})
    page = fn.find("meeting:ev1")
    fn.write_briefing(page["id"], {"summary": "First meeting with Dr. Park.",
                                   "points": ["Wants CV first"], "questions": ["Funding?"],
                                   "prep": ["Print CV"], "links": [{"title": "Thread", "url": "https://x.example"}]},
                      "12/02 07:00")
    kinds = [b["type"] for b in fn.blocks[page["id"]]]
    assert kinds == ["heading_2", "paragraph", "heading_3", "bulleted_list_item", "heading_3",
                     "bulleted_list_item", "heading_3", "to_do", "heading_3", "bulleted_list_item"]
    assert fn.get("meeting:ev1")["briefed"]


def test_sources_and_validation():
    for label, code in [("전화", "call"), ("Call", "call"), ("학교메일", "outlook"), ("Outlook", "outlook"),
                        ("Gmail", "gmail"), ("canvas", "canvas"), ("후속", "followup"), ("Meeting", "meeting")]:
        assert notion.canonical_source(label) == code
    assert notion.canonical_source("whatsapp") is None
    assert notion.canonical_status("기다리는 중") == "waiting" and notion.canonical_status(None) == "todo"
    ok = {"title": "x", "source": "call", "source_id": "call:a:1", "due": "2026-11-24T14:00-05:00"}
    assert validate(ok) is None
    assert validate(dict(ok, due="next Tuesday"))                       # free-text dates are rejected
    assert validate(dict(ok, source="whatsapp"))
    assert validate(dict(ok, status="someday"))
    assert validate({"action": "cancel", "target": "gmail:a:1"}) is None
    assert validate({"action": "cancel"})                               # needs a target
    assert validate({"action": "merge", "target": "gmail:a:1"})         # needs the new source_id
    assert validate({"action": "delete", "target": "gmail:a:1"})        # unknown action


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
