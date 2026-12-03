"""Notion to-do database: create, update, cancel, merge and close to-dos, track promises, write briefings.

Every to-do carries a `source_id` (the message or event it came from). When the same to-do arrives again
from another channel, the new ID is stored in the Linked IDs property, so lookups by either ID find it.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta

import requests

from .config import LANGUAGE, env

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"

# Property names and labels shown in Notion, per LANGUAGE.
LABELS = {
    "ko": {"title": "할일", "done": "완료", "due": "마감", "source": "출처", "link": "링크",
           "note": "메모", "key": "출처ID", "db_title": "할일",
           "status": "상태", "owner": "담당", "aliases": "연결ID", "history": "변경 기록", "briefing": "브리핑",
           "me": "나",
           "sources": {"call": "전화", "gmail": "Gmail", "outlook": "학교메일", "canvas": "Canvas",
                       "followup": "후속", "meeting": "회의"},
           "statuses": {"todo": "할 일", "waiting": "기다리는 중", "overdue": "지연", "cancelled": "취소됨"},
           "followup_title": "{owner}에게 '{title}' 확인하기",
           "briefing_head": "브리핑 · {when}", "sec_points": "핵심", "sec_questions": "확인할 것",
           "sec_prep": "준비", "sec_links": "자료"},
    "en": {"title": "Task", "done": "Done", "due": "Due", "source": "Source", "link": "Link",
           "note": "Note", "key": "Source ID", "db_title": "To-dos",
           "status": "Status", "owner": "Owner", "aliases": "Linked IDs", "history": "History", "briefing": "Briefing",
           "me": "me",
           "sources": {"call": "Call", "gmail": "Gmail", "outlook": "Outlook", "canvas": "Canvas",
                       "followup": "Follow-up", "meeting": "Meeting"},
           "statuses": {"todo": "To do", "waiting": "Waiting", "overdue": "Overdue", "cancelled": "Cancelled"},
           "followup_title": "Follow up with {owner}: {title}",
           "briefing_head": "Briefing · {when}", "sec_points": "Key points", "sec_questions": "Open questions",
           "sec_prep": "Prep", "sec_links": "Sources"},
}
SOURCE_COLORS = {"call": "red", "gmail": "orange", "outlook": "blue", "canvas": "purple",
                 "followup": "yellow", "meeting": "green"}
STATUS_COLORS = {"todo": "default", "waiting": "yellow", "overdue": "red", "cancelled": "gray"}
FOLLOW_UP_AFTER_DAYS = 3  # a promise with no date is chased after this many days

# Accept the canonical code or any label in any language.
SOURCE_ALIASES = {"phone": "call", "school mail": "outlook", "calendar": "meeting"}
STATUS_ALIASES: dict[str, str] = {}
for _l in LABELS.values():
    for _code, _label in _l["sources"].items():
        SOURCE_ALIASES[_label.lower()] = _code
        SOURCE_ALIASES[_code] = _code
    for _code, _label in _l["statuses"].items():
        STATUS_ALIASES[_label.lower()] = _code
        STATUS_ALIASES[_code] = _code


def canonical_source(value: str) -> str | None:
    return SOURCE_ALIASES.get(str(value).strip().lower())


def canonical_status(value: str | None) -> str | None:
    if not value:
        return "todo"
    return STATUS_ALIASES.get(str(value).strip().lower())


class NotionError(RuntimeError):
    pass


def page_id_from(text: str) -> str:
    """Pull the 32-hex page ID out of a Notion URL or ID."""
    m = re.findall(r"[0-9a-fA-F]{32}|[0-9a-fA-F-]{36}", text)
    if not m:
        raise NotionError(f"no page ID found in: {text}")
    return m[-1].replace("-", "")


def _plain(rich: list) -> str:
    return "".join(r.get("plain_text") or r.get("text", {}).get("content", "") for r in rich or [])


def _text(v: str) -> list:
    return [{"type": "text", "text": {"content": v[:1900]}}] if v else []


def _bracket(key: str) -> str:
    return f"[{key}]"


class Notion:
    def __init__(self, token: str | None = None, db_id: str | None = None, lang: str | None = None):
        self.token = token or env("NOTION_TOKEN")
        self.db_id = db_id if db_id is not None else env("NOTION_DB_ID")
        self.L = LABELS.get(lang or LANGUAGE, LABELS["en"])
        if not self.token:
            raise NotionError("NOTION_TOKEN is missing in .env")
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": VERSION,
            "Content-Type": "application/json",
        })

    def _req(self, method: str, path: str, **kw) -> dict:
        for attempt in range(4):
            r = self.s.request(method, API + path, timeout=30, **kw)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(float(r.headers.get("Retry-After", 2 ** attempt)))
                continue
            if not r.ok:
                raise NotionError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json()
        raise NotionError(f"{method} {path} failed after retries")

    # ---------------------------------------------------------------- database
    def schema(self) -> dict:
        L = self.L
        return {
            L["title"]: {"title": {}},
            L["done"]: {"checkbox": {}},
            L["due"]: {"date": {}},
            L["source"]: {"select": {"options": [
                {"name": L["sources"][c], "color": SOURCE_COLORS[c]} for c in SOURCE_COLORS]}},
            L["status"]: {"select": {"options": [
                {"name": L["statuses"][c], "color": STATUS_COLORS[c]} for c in STATUS_COLORS]}},
            L["owner"]: {"rich_text": {}},
            L["link"]: {"url": {}},
            L["note"]: {"rich_text": {}},
            L["history"]: {"rich_text": {}},
            L["briefing"]: {"checkbox": {}},
            L["key"]: {"rich_text": {}},
            L["aliases"]: {"rich_text": {}},
        }

    def create_db(self, parent_page: str) -> str:
        body = {
            "parent": {"type": "page_id", "page_id": page_id_from(parent_page)},
            "title": [{"type": "text", "text": {"content": self.L["db_title"]}}],
            "properties": self.schema(),
        }
        self.db_id = self._req("POST", "/databases", json=body)["id"]
        return self.db_id

    def check_db(self) -> list[str]:
        """Return the names of properties missing from the database."""
        props = self._req("GET", f"/databases/{self.db_id}")["properties"]
        return [name for name in self.schema() if name not in props]

    def ensure_schema(self) -> list[str]:
        """Add any missing properties (databases made by an older version). Returns what was added."""
        missing = self.check_db()
        if missing:
            schema = self.schema()
            self._req("PATCH", f"/databases/{self.db_id}", json={"properties": {m: schema[m] for m in missing}})
        return missing

    def _query(self, body: dict) -> list[dict]:
        out, cursor = [], None
        while True:
            b = dict(body, page_size=100)
            if cursor:
                b["start_cursor"] = cursor
            res = self._req("POST", f"/databases/{self.db_id}/query", json=b)
            out += res["results"]
            if not res.get("has_more"):
                return out
            cursor = res.get("next_cursor")

    def find(self, key: str) -> dict | None:
        """The to-do whose source ID or linked IDs include `key`."""
        L = self.L
        body = {"filter": {"or": [
            {"property": L["key"], "rich_text": {"equals": key}},
            {"property": L["aliases"], "rich_text": {"contains": _bracket(key)}},
        ]}, "page_size": 10}
        res = self._req("POST", f"/databases/{self.db_id}/query", json=body)["results"]
        # A merged duplicate keeps its own ID but is cancelled: prefer the to-do that is still alive.
        res.sort(key=lambda p: self.summary(p)["status"] == "cancelled")
        return res[0] if res else None

    # ---------------------------------------------------------------- reading
    def summary(self, page: dict) -> dict:
        L, p = self.L, page["properties"]

        def sel(name):
            return ((p.get(name) or {}).get("select") or {}).get("name")

        due = ((p.get(L["due"]) or {}).get("date") or {}).get("start")
        return {
            "page_id": page["id"],
            "source_id": _plain((p.get(L["key"]) or {}).get("rich_text")),
            "title": _plain((p.get(L["title"]) or {}).get("title")),
            "due": due,
            "status": canonical_status(sel(L["status"])) or "todo",
            "owner": _plain((p.get(L["owner"]) or {}).get("rich_text")) or L["me"],
            "source": canonical_source(sel(L["source"]) or "") or sel(L["source"]),
            "note": _plain((p.get(L["note"]) or {}).get("rich_text"))[:200],
            "done": bool((p.get(L["done"]) or {}).get("checkbox")),
            "briefed": bool((p.get(L["briefing"]) or {}).get("checkbox")),
            "linked_ids": re.findall(r"\[([^\]]+)\]", _plain((p.get(L["aliases"]) or {}).get("rich_text"))),
            "created": page.get("created_time"),
        }

    def open_tasks(self) -> list[dict]:
        """Every to-do that is not done and not cancelled, soonest due first."""
        L = self.L
        body = {"filter": {"and": [
            {"property": L["done"], "checkbox": {"equals": False}},
            {"property": L["status"], "select": {"does_not_equal": L["statuses"]["cancelled"]}},
        ]}, "sorts": [{"property": L["due"], "direction": "ascending"}]}
        return [self.summary(p) for p in self._query(body)]

    # ---------------------------------------------------------------- writing
    def _props(self, task: dict) -> dict:
        L = self.L
        code = canonical_source(task["source"])
        status = canonical_status(task.get("status")) or "todo"
        return {
            L["title"]: {"title": _text(task["title"])},
            L["source"]: {"select": {"name": L["sources"][code]}},
            L["status"]: {"select": {"name": L["statuses"][status]}},
            L["owner"]: {"rich_text": _text(task.get("owner") or "")},
            L["key"]: {"rich_text": _text(task["source_id"])},
            L["note"]: {"rich_text": _text(task.get("note", ""))},
            L["link"]: {"url": task.get("link") or None},
            L["due"]: {"date": {"start": task["due"]} if task.get("due") else None},
        }

    def upsert(self, task: dict, update_due: bool = False) -> str:
        """Create a new to-do -> 'created'; already there (by source or linked ID) -> 'skipped'.
        With update_due=True (Canvas), a to-do whose due date or title changed is patched -> 'updated'
        and the change is written to History. The Done checkbox is never touched."""
        for f in ("title", "source", "source_id"):
            if not task.get(f):
                raise NotionError(f"to-do is missing {f}: {task}")
        if canonical_source(task["source"]) is None:
            raise NotionError(f"unknown source: {task['source']}")
        L = self.L
        existing = self.find(task["source_id"])
        if existing is None:
            props = self._props(task)
            props[L["done"]] = {"checkbox": False}
            self._req("POST", "/pages", json={"parent": {"database_id": self.db_id}, "properties": props})
            return "created"
        if not update_due:
            return "skipped"
        cur = self.summary(existing)
        if _same_due(cur["due"], task.get("due")) and cur["title"] == task["title"]:
            return "skipped"
        change = []
        if not _same_due(cur["due"], task.get("due")):
            change.append(f"{L['due']} {_short(cur['due'])} → {_short(task.get('due'))}")
        if cur["title"] != task["title"]:
            change.append(f"{cur['title']} → {task['title']}")
        props = self._props(task)
        patch = {k: props[k] for k in (L["title"], L["due"], L["link"])}
        patch[L["history"]] = {"rich_text": _text(self._history_line(existing, "; ".join(change), task["source"]))}
        self._req("PATCH", f"/pages/{existing['id']}", json={"properties": patch})
        return "updated"

    def _history_line(self, page: dict, what: str, source: str | None = None) -> str:
        old = _plain((page["properties"].get(self.L["history"]) or {}).get("rich_text"))
        label = self.L["sources"].get(canonical_source(source or "") or "", "")
        line = f"{date.today().strftime('%m/%d')} {what}" + (f" ({label})" if label else "")
        return (line + ("\n" + old if old else ""))[:1900]

    def _aliases_with(self, page: dict, key: str | None) -> dict | None:
        if not key:
            return None
        old = _plain((page["properties"].get(self.L["aliases"]) or {}).get("rich_text"))
        if _bracket(key) in old or _plain((page["properties"].get(self.L["key"]) or {}).get("rich_text")) == key:
            return None
        return {"rich_text": _text((old + " " + _bracket(key)).strip())}

    def apply(self, action: dict) -> str:
        """Change an existing to-do. action: update | cancel | merge | close, with `target` = its source ID.
        Returns 'updated' | 'cancelled' | 'merged' | 'closed' | 'skipped' (already applied) | 'missing'."""
        L, kind = self.L, action["action"]
        page = self.find(action["target"])
        if page is None:
            return "missing"
        new_id = action.get("source_id")
        props: dict = {}
        why = (action.get("reason") or "").strip()
        other = self.find(new_id) if new_id and new_id != action["target"] else None
        if other is not None:
            if other["id"] == page["id"] or kind != "merge":
                return "skipped"  # this message was already applied
            # Two to-dos that already exist are the same job: keep the target, close the duplicate as cancelled.
            dup = self.summary(other)
            self._req("PATCH", f"/pages/{other['id']}", json={"properties": {
                L["status"]: {"select": {"name": L["statuses"]["cancelled"]}},
                L["history"]: {"rich_text": _text(self._history_line(other, f"→ {self.summary(page)['title']}"))},
            }})
            if dup["due"] and not self.summary(page)["due"]:
                props[L["due"]] = {"date": {"start": dup["due"]}}
            linked = " ".join(_bracket(k) for k in dup["linked_ids"])
            if linked:
                cur = _plain((page["properties"].get(L["aliases"]) or {}).get("rich_text"))
                page["properties"][L["aliases"]] = {"rich_text": _text((cur + " " + linked).strip())}
        if kind == "update":
            change = []
            cur = self.summary(page)
            if "due" in action and not _same_due(cur["due"], action["due"]):
                props[L["due"]] = {"date": {"start": action["due"]} if action["due"] else None}
                change.append(f"{L['due']} {_short(cur['due'])} → {_short(action['due'])}")
            if action.get("title") and action["title"] != cur["title"]:
                props[L["title"]] = {"title": _text(action["title"])}
                change.append(f"{cur['title']} → {action['title']}")
            if action.get("owner"):
                props[L["owner"]] = {"rich_text": _text(action["owner"])}
            if action.get("status"):
                props[L["status"]] = {"select": {"name": L["statuses"][canonical_status(action["status"])]}}
            what, result = "; ".join(change + ([why] if why else [])) or "updated", "updated"
        elif kind == "cancel":
            props[L["status"]] = {"select": {"name": L["statuses"]["cancelled"]}}
            what, result = f"{L['statuses']['cancelled']}" + (f": {why}" if why else ""), "cancelled"
        elif kind == "merge":
            if action.get("due") and not self.summary(page)["due"] and L["due"] not in props:
                props[L["due"]] = {"date": {"start": action["due"]}}
            what, result = ("+ " + why) if why else "+", "merged"
        elif kind == "close":
            props[L["done"]] = {"checkbox": True}
            what, result = "✓" + (f" {why}" if why else ""), "closed"
        else:
            raise NotionError(f"unknown action: {kind}")
        props[L["history"]] = {"rich_text": _text(self._history_line(page, what, action.get("source")))}
        aliases = self._aliases_with(page, new_id)
        if aliases:
            props[L["aliases"]] = aliases
        self._req("PATCH", f"/pages/{page['id']}", json={"properties": props})
        return result

    # ---------------------------------------------------------------- promises
    def chase_overdue(self, today: date) -> list[dict]:
        """Waiting items past their date (or older than FOLLOW_UP_AFTER_DAYS with no date) become Overdue,
        and each gets a follow-up to-do for the user. Returns the follow-ups created."""
        L = self.L
        body = {"filter": {"and": [
            {"property": L["done"], "checkbox": {"equals": False}},
            {"property": L["status"], "select": {"equals": L["statuses"]["waiting"]}},
        ]}}
        made = []
        for page in self._query(body):
            s = self.summary(page)
            if s["due"]:
                late = _due_date(s["due"]) < today
            else:
                created = _due_date(s["created"]) if s["created"] else today
                late = created <= today - timedelta(days=FOLLOW_UP_AFTER_DAYS)
            if not late:
                continue
            self._req("PATCH", f"/pages/{page['id']}", json={"properties": {
                L["status"]: {"select": {"name": L["statuses"]["overdue"]}},
                L["history"]: {"rich_text": _text(self._history_line(page, L["statuses"]["overdue"]))},
            }})
            follow = {
                "title": L["followup_title"].format(owner=s["owner"], title=s["title"])[:200],
                "source": "followup", "source_id": f"followup:{s['source_id']}",
                "due": today.isoformat(), "note": s["note"], "status": "todo",
            }
            if self.upsert(follow) == "created":
                made.append({"title": follow["title"], "waiting_on": s["owner"], "was_due": s["due"]})
        return made

    # ---------------------------------------------------------------- briefings
    def write_briefing(self, page_id: str, brief: dict, when: str) -> None:
        """Append a briefing to the to-do's page body and tick its Briefing box."""
        L = self.L

        def para(t, kind="paragraph"):
            return {"object": "block", "type": kind, kind: {"rich_text": _text(t)}}

        blocks = [{"object": "block", "type": "heading_2",
                   "heading_2": {"rich_text": _text(L["briefing_head"].format(when=when))}}]
        if brief.get("summary"):
            blocks.append(para(brief["summary"]))
        for key, items, kind in (("sec_points", brief.get("points"), "bulleted_list_item"),
                                 ("sec_questions", brief.get("questions"), "bulleted_list_item"),
                                 ("sec_prep", brief.get("prep"), "to_do")):
            if items:
                blocks.append(para(L[key], "heading_3"))
                for it in items:
                    b = para(it, kind)
                    if kind == "to_do":
                        b["to_do"]["checked"] = False
                    blocks.append(b)
        links = [x for x in brief.get("links") or [] if x.get("url")]
        if links:
            blocks.append(para(L["sec_links"], "heading_3"))
            for x in links:
                blocks.append({"object": "block", "type": "bulleted_list_item", "bulleted_list_item": {
                    "rich_text": [{"type": "text", "text": {"content": (x.get("title") or x["url"])[:300],
                                                            "link": {"url": x["url"]}}}]}})
        self._req("PATCH", f"/blocks/{page_id}/children", json={"children": blocks[:100]})
        self._req("PATCH", f"/pages/{page_id}", json={"properties": {L["briefing"]: {"checkbox": True}}})


def _due_date(v: str) -> date:
    return date.fromisoformat(v[:10])


def _short(v: str | None) -> str:
    return v[5:10].replace("-", "/") if v else "-"


def _same_due(a: str | None, b: str | None) -> bool:
    """Notion returns '2026-11-25T23:59:00.000-05:00', so compare to the minute."""
    if not a or not b:
        return a == b
    return a[:16] == b[:16]
