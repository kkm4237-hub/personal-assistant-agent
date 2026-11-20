"""Write to-dos into a Notion database. `source_id` is the de-duplication key."""
from __future__ import annotations

import re
import time

import requests

from .config import LANGUAGE, env

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"

# Property names and source labels shown in Notion, per LANGUAGE.
LABELS = {
    "ko": {"title": "할일", "done": "완료", "due": "마감", "source": "출처", "link": "링크",
           "note": "메모", "key": "출처ID", "db_title": "할일",
           "sources": {"call": "전화", "gmail": "Gmail", "outlook": "학교메일", "canvas": "Canvas"}},
    "en": {"title": "Task", "done": "Done", "due": "Due", "source": "Source", "link": "Link",
           "note": "Note", "key": "Source ID", "db_title": "To-dos",
           "sources": {"call": "Call", "gmail": "Gmail", "outlook": "Outlook", "canvas": "Canvas"}},
}
COLORS = {"call": "red", "gmail": "orange", "outlook": "blue", "canvas": "purple"}

# Accept the canonical code or any label in any language.
SOURCE_ALIASES = {"phone": "call", "school mail": "outlook"}
for _l in LABELS.values():
    for _code, _label in _l["sources"].items():
        SOURCE_ALIASES[_label.lower()] = _code
        SOURCE_ALIASES[_code] = _code


def canonical_source(value: str) -> str | None:
    return SOURCE_ALIASES.get(str(value).strip().lower())


class NotionError(RuntimeError):
    pass


def page_id_from(text: str) -> str:
    """Pull the 32-hex page ID out of a Notion URL or ID."""
    m = re.findall(r"[0-9a-fA-F]{32}|[0-9a-fA-F-]{36}", text)
    if not m:
        raise NotionError(f"no page ID found in: {text}")
    return m[-1].replace("-", "")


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

    # ---- database ----
    def schema(self) -> dict:
        L = self.L
        return {
            L["title"]: {"title": {}},
            L["done"]: {"checkbox": {}},
            L["due"]: {"date": {}},
            L["source"]: {"select": {"options": [
                {"name": L["sources"][c], "color": COLORS[c]} for c in ("call", "gmail", "outlook", "canvas")]}},
            L["link"]: {"url": {}},
            L["note"]: {"rich_text": {}},
            L["key"]: {"rich_text": {}},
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

    def find(self, key: str) -> dict | None:
        body = {"filter": {"property": self.L["key"], "rich_text": {"equals": key}}, "page_size": 1}
        res = self._req("POST", f"/databases/{self.db_id}/query", json=body)["results"]
        return res[0] if res else None

    # ---- to-dos ----
    def _props(self, task: dict) -> dict:
        L = self.L

        def text(v: str) -> list:
            return [{"type": "text", "text": {"content": v[:1900]}}] if v else []

        code = canonical_source(task["source"])
        return {
            L["title"]: {"title": text(task["title"])},
            L["source"]: {"select": {"name": L["sources"][code]}},
            L["key"]: {"rich_text": text(task["source_id"])},
            L["note"]: {"rich_text": text(task.get("note", ""))},
            L["link"]: {"url": task.get("link") or None},
            L["due"]: {"date": {"start": task["due"]} if task.get("due") else None},
        }

    def upsert(self, task: dict, update_due: bool = False) -> str:
        """Create a new to-do -> 'created'; already there -> 'skipped'.
        With update_due=True, an existing to-do whose due date or title changed is patched -> 'updated'
        (the Done checkbox is never touched)."""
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
        cur = existing["properties"]
        cur_due = (cur[L["due"]]["date"] or {}).get("start") if cur.get(L["due"]) else None
        cur_title = "".join(t["plain_text"] for t in cur[L["title"]]["title"])
        if _same_due(cur_due, task.get("due")) and cur_title == task["title"]:
            return "skipped"
        props = self._props(task)
        keep = (L["title"], L["due"], L["link"], L["note"])
        self._req("PATCH", f"/pages/{existing['id']}", json={"properties": {k: props[k] for k in keep}})
        return "updated"


def _same_due(a: str | None, b: str | None) -> bool:
    """Notion returns '2026-11-25T23:59:00.000-05:00', so compare to the minute."""
    if not a or not b:
        return a == b
    return a[:16] == b[:16]
