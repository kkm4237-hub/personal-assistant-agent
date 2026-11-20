"""Personal assistant CLI.

  python -m pa setup-notion <Notion page URL>   create the to-do database (once)
  python -m pa check                            check the configuration
  python -m pa collect                          sync Canvas + print the mail search start time (JSON)
  python -m pa calls                            transcribe new call recordings -> pending transcripts (JSON)
  python -m pa calls-done <transcript...>       remove transcripts whose to-dos were pushed
  python -m pa push <tasks.json>                write the to-dos Claude extracted into Notion
  python -m pa mark-run                         record this mail run (start point for the next one)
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
from .notion import Notion, NotionError, canonical_source

DUE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$")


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
            missing = n.check_db()
            status["notion"] = "OK" if not missing else f"missing properties: {missing}"
            ok = ok and not missing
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
    try:
        result["canvas"] = canvas.sync(Notion()) if env("CANVAS_ICS_URL") else "skipped"
    except Exception as e:  # a Canvas failure must not stop the mail run
        result["canvas"] = f"error: {e}"
    out(result)
    return 0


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


def validate(task: dict) -> str | None:
    for f in ("title", "source", "source_id"):
        if not str(task.get(f, "")).strip():
            return f"missing {f}"
    if canonical_source(task["source"]) is None:
        return f"unknown source {task['source']!r} (use call / gmail / outlook / canvas)"
    if task.get("due") and not DUE_RE.match(task["due"]):
        return f"bad due date format: {task['due']} (use YYYY-MM-DD or YYYY-MM-DDTHH:MM±hh:mm)"
    return None


def cmd_push(args: list[str]) -> int:
    if not args:
        print("usage: python -m pa push <tasks.json>")
        return 2
    path = Path(args[0])
    tasks = json.loads(path.read_text(encoding="utf-8-sig"))  # tolerate a BOM from PowerShell-written files
    if isinstance(tasks, dict):
        tasks = tasks.get("tasks", [])
    n = Notion()
    counts = {"created": 0, "skipped": 0, "invalid": []}
    for t in tasks:
        err = validate(t)
        if err:
            counts["invalid"].append({"task": t.get("title"), "error": err})
            continue
        counts[n.upsert(t)] += 1
    done = INBOX / "done"
    done.mkdir(parents=True, exist_ok=True)
    if path.resolve().parent == INBOX.resolve():
        shutil.move(str(path), done / path.name)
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
    "push": cmd_push,
    "mark-run": cmd_mark_run,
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
