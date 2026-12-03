"""Personal assistant CLI.

  python -m pa setup-notion <Notion page URL>   create the to-do database (once)
  python -m pa check                            check the configuration
  python -m pa collect                          sync Canvas + print the mail search start time (JSON)
  python -m pa calls                            transcribe new call recordings -> pending transcripts (JSON)
  python -m pa calls-done <transcript...>       remove transcripts whose to-dos were pushed
  python -m pa open-tasks                       open to-dos (not done, not cancelled) for matching changes (JSON)
  python -m pa push <tasks.json>                apply what Claude extracted: create / update / cancel / merge / close
  python -m pa mark-run                         record this mail run (start point for the next one)
  python -m pa agenda [days]                    to-dos due within `days` (default 2) that have no briefing yet (JSON)
  python -m pa brief <briefings.json>           write briefings into to-do pages (creating meeting to-dos if needed)
  python -m pa config <KEY> <VALUE>             write a non-secret setting to .env (LANGUAGE, TIMEZONE, RECORDINGS_DIR ...)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import calls, canvas
from .config import INBOX, LANGUAGE, TZ, env, load_state, save_state, set_env_value
from .notion import Notion, NotionError, canonical_source, canonical_status

DUE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$")
ACTIONS = {"create", "update", "cancel", "merge", "close"}


def out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def now() -> datetime:
    return datetime.now(ZoneInfo(TZ))


def cmd_setup_notion(args: list[str]) -> int:
    if not args:
        print("usage: python -m pa setup-notion <Notion page URL>")
        return 2
    n = Notion(db_id="")
    if env("NOTION_DB_ID"):
        print(f"NOTION_DB_ID is already set: {env('NOTION_DB_ID')} (delete it from .env to create a new database)")
        return 1
    db = n.create_db(args[0])
    set_env_value("NOTION_DB_ID", db)
    print(f"created the to-do database and saved its ID to .env: {db}")
    return 0


def cmd_check(_: list[str]) -> int:
    status, ok = {}, True
    try:
        n = Notion()
        if not n.db_id:
            status["notion"] = "NOTION_DB_ID missing -> python -m pa setup-notion <page URL>"
            ok = False
        else:
            added = n.ensure_schema()  # databases made by an older version get the new properties
            status["notion"] = "OK" + (f" (added properties: {', '.join(added)})" if added else "")
    except NotionError as e:
        status["notion"] = str(e)
        ok = False
    status["canvas"] = "OK" if env("CANVAS_ICS_URL") else "CANVAS_ICS_URL not set (Canvas skipped)"
    rec = env("RECORDINGS_DIR")
    status["recordings"] = ("OK" if Path(rec).exists() else f"folder not found: {rec}") if rec \
        else "RECORDINGS_DIR not set (calls skipped)"
    status["language"], status["timezone"] = LANGUAGE, TZ
    status["last_run"] = load_state().get("last_run")
    status["ready"] = ok
    out(status)
    return 0 if ok else 1


def cmd_collect(_: list[str]) -> int:
    """Mail run: sync Canvas and report where the mail search starts. Calls are handled by `calls`."""
    state = load_state()
    result = {
        "now": now().isoformat(timespec="minutes"),
        "emails_since": state.get("last_run") or (now() - timedelta(days=1)).isoformat(timespec="minutes"),
    }
    n = Notion()
    try:
        result["canvas"] = canvas.sync(n) if env("CANVAS_ICS_URL") else "skipped"
    except Exception as e:  # a Canvas failure must not stop the mail run
        result["canvas"] = f"error: {e}"
    try:
        result["followups"] = n.chase_overdue(now().date())
    except NotionError as e:
        result["followups_error"] = str(e)
    out(result)
    return 0


def cmd_open_tasks(_: list[str]) -> int:
    tasks = Notion().open_tasks()
    keep = ("source_id", "title", "due", "status", "owner", "source", "note", "linked_ids")
    out([{k: t[k] for k in keep} for t in tasks])
    return 0


def cmd_agenda(args: list[str]) -> int:
    days = int(args[0]) if args else 2
    today, horizon = now().date().isoformat(), (now() + timedelta(days=days)).date().isoformat()
    items = [t for t in Notion().open_tasks()
             if t["status"] == "todo" and not t["briefed"] and t["due"] and today <= t["due"][:10] <= horizon]
    keep = ("source_id", "title", "due", "source", "owner", "note")
    out({"now": now().isoformat(timespec="minutes"), "until": horizon,
         "tasks": [{k: t[k] for k in keep} for t in items]})
    return 0


def cmd_brief(args: list[str]) -> int:
    """briefings.json: [{"target": source_id} or {"create": {to-do}}, "summary", "points", "questions",
    "prep", "links": [{"title", "url"}]}]"""
    if not args:
        print("usage: python -m pa brief <briefings.json>")
        return 2
    path = Path(args[0])
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    n = Notion()
    when = now().strftime("%m/%d %H:%M")
    counts = {"briefed": 0, "created": 0, "missing": []}
    for b in items:
        if b.get("create"):
            err = validate(dict(b["create"], action="create"))
            if err:
                counts["missing"].append({"briefing": b["create"].get("title"), "error": err})
                continue
            if n.upsert(b["create"]) == "created":
                counts["created"] += 1
            key = b["create"]["source_id"]
        else:
            key = b.get("target", "")
        page = n.find(key) if key else None
        if page is None:
            counts["missing"].append({"briefing": key, "error": "to-do not found"})
            continue
        n.write_briefing(page["id"], b, when)
        counts["briefed"] += 1
    _archive(path)
    out(counts)
    return 0 if not counts["missing"] else 1


def cmd_calls(_: list[str]) -> int:
    """Call run: transcribe new recordings -> transcripts whose to-dos are not extracted yet."""
    try:
        pending = calls.process()
    except calls.Busy as e:
        out({"pending": [], "busy": str(e)})
        return 0
    except FileNotFoundError as e:
        out({"pending": [], "error": str(e)})
        return 1
    out({"pending": pending})
    return 0


def cmd_calls_done(args: list[str]) -> int:
    if not args:
        print("usage: python -m pa calls-done <transcript path> [...]")
        return 2
    print(f"transcripts still pending: {calls.done(args)}")
    return 0


def validate(item: dict) -> str | None:
    """Check one entry of a push file. Returns an error message or None."""
    action = item.get("action", "create")
    if action not in ACTIONS:
        return f"unknown action {action!r} (use {', '.join(sorted(ACTIONS))})"
    if action == "create":
        for f in ("title", "source", "source_id"):
            if not str(item.get(f, "")).strip():
                return f"missing {f}"
    else:
        if not str(item.get("target", "")).strip():
            return f"{action} needs a target (the source_id of the existing to-do)"
        if action == "merge" and not item.get("source_id"):
            return "merge needs the new message's source_id"
    if item.get("source") and canonical_source(item["source"]) is None:
        return f"unknown source {item['source']!r} (use call / gmail / outlook / canvas / meeting)"
    if item.get("status") and canonical_status(item["status"]) is None:
        return f"unknown status {item['status']!r} (use todo / waiting)"
    if item.get("due") and not DUE_RE.match(item["due"]):
        return f"bad due date format: {item['due']} (use YYYY-MM-DD or YYYY-MM-DDTHH:MM±hh:mm)"
    return None


def _archive(path: Path) -> None:
    done = INBOX / "done"
    done.mkdir(parents=True, exist_ok=True)
    if path.resolve().parent == INBOX.resolve():
        shutil.move(str(path), done / path.name)


def cmd_push(args: list[str]) -> int:
    if not args:
        print("usage: python -m pa push <tasks.json>")
        return 2
    path = Path(args[0])
    items = json.loads(path.read_text(encoding="utf-8-sig"))  # tolerate a BOM from PowerShell-written files
    if isinstance(items, dict):
        items = items.get("tasks", [])
    n = Notion()
    counts = {"created": 0, "skipped": 0, "updated": 0, "cancelled": 0, "merged": 0, "closed": 0,
              "missing": [], "invalid": []}
    for it in items:
        err = validate(it)
        if err:
            counts["invalid"].append({"item": it.get("title") or it.get("target"), "error": err})
            continue
        if it.get("action", "create") == "create":
            counts[n.upsert(it)] += 1
        else:
            r = n.apply(it)
            if r == "missing":
                counts["missing"].append(it["target"])
            else:
                counts[r] += 1
    _archive(path)
    out(counts)
    return 0 if not counts["invalid"] else 1


PUBLIC_KEYS = {"LANGUAGE", "TIMEZONE", "RECORDINGS_DIR", "CANVAS_DAYS_AHEAD", "CALLS_FIRST_DAYS",
               "WHISPER_MODEL", "WHISPER_LANGUAGE"}


def cmd_config(args: list[str]) -> int:
    """Set a non-secret value in .env. Secrets (NOTION_TOKEN, CANVAS_ICS_URL) are pasted into .env by hand."""
    if len(args) != 2 or args[0] not in PUBLIC_KEYS:
        print(f"usage: python -m pa config <KEY> <VALUE>   KEY: {', '.join(sorted(PUBLIC_KEYS))}")
        print("Secrets (NOTION_TOKEN, CANVAS_ICS_URL) are not set here: open .env in Notepad and paste them.")
        return 2
    key, value = args
    if key == "LANGUAGE" and value not in ("ko", "en"):
        print("LANGUAGE must be ko or en")
        return 2
    if key == "TIMEZONE":
        try:
            ZoneInfo(value)
        except Exception:
            print(f"unknown time zone: {value} (example: America/New_York, Asia/Seoul)")
            return 2
    if key == "RECORDINGS_DIR" and not Path(value).exists():
        print(f"warning: folder does not exist yet: {value}")
    set_env_value(key, value)
    print(f"{key}={value}")
    return 0


def cmd_mark_run(_: list[str]) -> int:
    state = load_state()
    state["last_run"] = now().isoformat(timespec="minutes")
    save_state(state)
    print(state["last_run"])
    return 0


COMMANDS = {
    "setup-notion": cmd_setup_notion,
    "check": cmd_check,
    "collect": cmd_collect,
    "calls": cmd_calls,
    "calls-done": cmd_calls_done,
    "open-tasks": cmd_open_tasks,
    "push": cmd_push,
    "mark-run": cmd_mark_run,
    "agenda": cmd_agenda,
    "brief": cmd_brief,
    "config": cmd_config,
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    try:
        return COMMANDS[sys.argv[1]](sys.argv[2:])
    except NotionError as e:
        print(f"Notion error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
